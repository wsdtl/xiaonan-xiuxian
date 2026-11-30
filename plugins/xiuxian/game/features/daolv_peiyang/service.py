"""当前同行道侣培养的事务编排。"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from plugins.xiuxian.game.core.item_catalog import ItemDetail, ItemCatalogError, ItemCatalogService

from plugins.xiuxian.game.core.asset import (
    InventoryStack,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryChangeError,
    LawReserveMissingError,
)

from plugins.xiuxian.game.core.companion import (
    CompanionCultivationError,
    CompanionService,
    CompanionStateError,
    NoActiveCompanionError,
)
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, positive_int
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.forging import ForgingService
from plugins.xiuxian.game.core.growth import GrowthService, GrowthError
from plugins.xiuxian.game.core.medicine import MedicineService
from plugins.xiuxian.game.features.presentation import require_mapping

from .contracts import (
    CompanionBreakthroughCandidate,
    CompanionBreakthroughOffer,
    CompanionBreakthroughRequest,
    CompanionBreakthroughResult,
    CompanionCultivationConflictError,
    CompanionCultivationFeatureError,
    CompanionCultivationSlot,
    CompanionCultivationView,
    CompanionLawRequest,
    CompanionLawSlot,
    CompanionLawResult,
)
from plugins.xiuxian.game.features.peiyang_failures import FormatError, BreakthroughRequestConflict, BreakthroughStateChanged, MedicineMissing, MedicineNotInRing, WrongMedicine


class CompanionCultivationFeature:
    """只操作当前同行道侣；不提供功法、真意手动装配。"""

    def __init__(
        self,
        data: JsonDataService,
        companion: CompanionService,
        assets: AssetService,
        items: ItemCatalogService,
        medicine: MedicineService,
        growth: GrowthService,
        forging: ForgingService,
        database: DatabaseService,
    ) -> None:
        self._data = data
        self._companion = companion
        self._assets = assets
        self._medicine = medicine
        self._items = items
        self._growth = growth
        self._forging = forging
        self._database = database
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("道侣培养玩法微服务已经初始化")
        for ready, label in (
            (self._companion.status().initialized, "道侣核心"),
            (self._assets.status().initialized, "资产核心"),
            (self._items.status().initialized, "物品核心"),
            (self._growth.status().initialized, "成长核心"),
            (self._forging.status().initialized, "炼器核心"),
            (self._database.status().initialized, "数据库核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于道侣培养玩法启动")
        self._initialized = True

    async def inspect(self, game_user_id: str) -> CompanionCultivationView:
        self._require_initialized()
        try:
            instance = (await self._companion.active_instance(game_user_id)).instance
            definition = self._companion.definition(instance.companion_id)
            realm = self._growth.realm(instance.realm_id)
            weapon_stage_definition = self._forging.stage_by_name(instance.weapon_stage)
            weapon_stage = weapon_stage_definition.name
            open_law_slots = weapon_stage_definition.open_law_slots
            return CompanionCultivationView(
                definition,
                instance,
                realm.name,
                weapon_stage,
                open_law_slots,
                tuple(
                    (
                        category,
                        tuple(
                            self._cultivation_slot(category, content_id, grade_id)
                            for content_id, grade_id in zip(
                                content_ids, instance.cultivation_grades[category], strict=True,
                            )
                        ),
                    )
                    for category, content_ids in instance.cultivation.items()
                ),
                tuple(
                    CompanionLawSlot(slot, law_id, self._data.entity("器律", law_id)["名称"])
                    for slot, law_id in enumerate(instance.weapon_laws, start=1)
                    if law_id is not None
                ),
                self._growth.experience_required(instance.level),
                self._forging.weapon_experience_required(instance.weapon_level),
                breakthrough=await self.breakthrough_offer(game_user_id),
            )
        except (CompanionStateError, CompanionCultivationError, ValueError) as exc:
            raise CompanionCultivationFeatureError(str(exc)) from exc

    def _cultivation_slot(self, category: str, content_id: str, grade_id: str) -> CompanionCultivationSlot:
        name = self._data.entity(category, content_id)["名称"]
        return CompanionCultivationSlot(content_id, name, grade_id, self._assets.grade(grade_id).name)

    async def breakthrough_offer(self, game_user_id: str) -> CompanionBreakthroughOffer:
        """道侣能不能突破、下一境界是什么、有哪些突破丹可用。

        与人物培养同一套分法：规则问道侣核心，候选问丹药核心，这一层只拼装。
        """

        try:
            preview = await self._companion.breakthrough_preview(game_user_id)
        except (CompanionStateError, CompanionCultivationError, ValueError) as exc:
            raise CompanionCultivationFeatureError(str(exc)) from exc
        if not preview.can_breakthrough:
            return CompanionBreakthroughOffer(preview)
        medicines = self._medicine.breakthrough_medicines(preview.next_realm_id)
        return CompanionBreakthroughOffer(
            preview,
            tuple(
                CompanionBreakthroughCandidate(one.medicine_id, one.name, one.permanent)
                for one in medicines
            ),
        )

    @replay_after_race("request")
    async def breakthrough(
        self, request: CompanionBreakthroughRequest
    ) -> CompanionBreakthroughResult:
        self._require_initialized()
        if not isinstance(request.medicine, str):
            raise FormatError()
        medicine = self._resolve_item(request.medicine, "丹药") if request.medicine.strip() else None
        medicine_id = medicine.item_id if medicine is not None else ""
        medicine_name = medicine.name if medicine is not None else ""
        committed = await self._database.committed_transaction(
            request.game_user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "道侣突破":
                raise BreakthroughRequestConflict()
            payload = require_mapping(committed.payload, "道侣突破回执")
            if not ("道侣编号" in payload and "道侣名称" in payload and "突破后境界" in payload and "丹药编号" in payload and "丹药名称" in payload and "丹药品级" in payload):
                raise CompanionCultivationConflictError("道侣突破回执字段不完整")
            if payload["丹药编号"] != medicine_id:
                raise BreakthroughRequestConflict()
            try:
                view = await self.inspect(request.game_user_id)
            except CompanionStateError as exc:
                raise CompanionCultivationFeatureError(str(exc)) from exc
            companion_id = str(payload["道侣编号"])
            realm_name = str(payload["突破后境界"])
            return CompanionBreakthroughResult(
                view,
                str(payload["丹药名称"]),
                str(payload["丹药品级"]),
                True,
                companion_id,
                str(payload["道侣名称"]),
                realm_name,
            )
        try:
            stack = await self._lowest_inventory_stack(request.game_user_id, medicine_id) if medicine_id else None
            medicine_grade = stack.grade.name if stack is not None else ""
            plan = await self._companion.plan_breakthrough(
                request.game_user_id, medicine_id=medicine_id,
                permanent_attribute_multiplier=float(stack.grade.ability_multiplier) if stack is not None else 1.0,
            )
            inventory_operations = ()
            if stack is not None:
                inventory_plan = await self._assets.plan_inventory_changes(
                    request.game_user_id, (InventoryAdjustment(medicine_id, stack.grade.grade_id, -1),),
                )
                inventory_operations = inventory_plan.operations
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "道侣突破",
                    inventory_operations + plan.operations,
                    {
                        "道侣编号": plan.companion_id,
                        "道侣名称": self._companion.definition(plan.companion_id).name,
                        "突破后境界": plan.realm_name_after,
                        "丹药编号": medicine_id,
                        "丹药名称": medicine_name,
                        "丹药品级": medicine_grade,
                    },
                )
            )
            view = await self.inspect(request.game_user_id)
        except StateConflictError as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            raise CompanionCultivationConflictError(
                "道侣或纳戒已经变化,请重试", code="状态变化",
            ) from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            raise BreakthroughRequestConflict() from exc
        except (
            AssetStateError,
            CompanionCultivationError,
            CompanionStateError,
            InventoryChangeError,
            GrowthError,
        ) as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            code = exc.reason if isinstance(exc, CompanionCultivationError) else ""
            if isinstance(exc, NoActiveCompanionError):
                code = "无同行道侣"
            raise CompanionCultivationFeatureError(str(exc), code=code) from exc
        return CompanionBreakthroughResult(
            view, medicine_name, medicine_grade, receipt.replayed,
            plan.companion_id, self._companion.definition(plan.companion_id).name,
            plan.realm_name_after,
        )

    @replay_after_race("request")
    async def forge_law(self, request: CompanionLawRequest) -> CompanionLawResult:
        self._require_initialized()
        positive_int(request.slot, "器律孔位", error=CompanionCultivationFeatureError)
        law_id = self._resolve_entity("器律", request.law)
        committed = await self._database.committed_transaction(
            request.game_user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "道侣覆炼":
                raise CompanionCultivationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "道侣覆炼回执")
            if not ("道侣编号" in payload and "道侣名称" in payload and "器律名称" in payload):
                raise CompanionCultivationConflictError("道侣覆炼回执字段不完整")
            if (
                str(payload.get("器律编号") or "") != law_id
                or int(payload.get("孔位") or 0) != request.slot
            ):
                raise CompanionCultivationConflictError("请求编号已经用于其他覆炼")
            try:
                view = await self.inspect(request.game_user_id)
            except CompanionStateError as exc:
                raise CompanionCultivationFeatureError(str(exc)) from exc
            law_name = str(payload["器律名称"])
            return CompanionLawResult(
                view, law_name, request.slot, True, str(payload["道侣编号"]),
                str(payload["道侣名称"]),
            )
        try:
            plan = await self._companion.plan_weapon_law(
                request.game_user_id, law_id=law_id, slot=request.slot
            )
            reserve_plan = await self._assets.plan_law_reserve_consumption(
                request.game_user_id, law_id
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "道侣覆炼",
                    plan.operations + (reserve_plan.operation,),
                    {
                        "道侣编号": plan.companion_id,
                        "道侣名称": self._companion.definition(plan.companion_id).name,
                        "器律编号": law_id,
                        "器律名称": plan.law_name,
                        "孔位": request.slot,
                    },
                )
            )
            view = await self.inspect(request.game_user_id)
        except StateConflictError as exc:
            raise CompanionCultivationConflictError(
                "道侣武器或器藏已经变化,请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            raise CompanionCultivationConflictError("请求编号已经用于其他操作") from exc
        except (AssetStateError, CompanionCultivationError, CompanionStateError) as exc:
            if isinstance(exc, NoActiveCompanionError):
                code = "no_companion"
            elif isinstance(exc, LawReserveMissingError):
                code = "no_law"
            elif isinstance(exc, CompanionCultivationError) and exc.reason == "孔位不可用":
                code = "invalid_slot"
            else:
                code = ""
            raise CompanionCultivationFeatureError(str(exc), code=code) from exc
        return CompanionLawResult(
            view, plan.law_name, plan.slot, receipt.replayed,
            plan.companion_id, self._companion.definition(plan.companion_id).name,
        )

    async def _lowest_inventory_stack(
        self, game_user_id: str, item_id: str
    ) -> InventoryStack:
        stacks = await self._assets.inventory_stacks(game_user_id, item_id)
        if not stacks:
            raise MedicineNotInRing()
        return stacks[0]

    def _resolve_item(self, identifier: str, category: str) -> ItemDetail:
        try:
            item = self._items.inspect_entity(identifier)
        except ItemCatalogError as exc:
            raise MedicineMissing() from exc
        if item.category != category:
            raise WrongMedicine()
        return item

    def _resolve_entity(self, section: str, identifier: str) -> str:
        query = str(identifier or "").strip()
        if not query:
            raise CompanionCultivationFeatureError(f"{section }编号或名称不能为空")
        try:
            self._data.entity(section, query)
        except JsonDataError:
            matches = tuple(
                entity_id
                for entity_id, value in self._data.entities(section).items()
                if str(value.get("名称") or "").strip() == query
            )
            if len(matches) != 1:
                raise CompanionCultivationFeatureError(
                    f"{section }[{query }]目前不存在"
                ) from None
            return matches[0]
        return query

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("道侣培养玩法微服务尚未初始化")


__all__ = ["CompanionCultivationFeature"]
