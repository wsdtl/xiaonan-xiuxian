"""当前同行道侣培养的事务编排。"""

from __future__ import annotations

from game.core.database import replay_after_race

from game.core.item_catalog import ItemDetail, ItemCatalogError, ItemCatalogService

from game.core.asset import (
    InventoryStack,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryChangeError,
)

from collections.abc import Mapping

from game.core.companion import (
    CompanionCultivationError,
    CompanionService,
    CompanionStateError,
)
from game.core.data import JsonDataError, JsonDataService, positive_int
from game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from game.core.forging import ForgingService
from game.core.growth import GrowthService, GrowthError
from game.core.medicine import MedicineService
from game.features.presentation import require_mapping

from .contracts import (
    CompanionBreakthroughCandidate,
    CompanionBreakthroughOffer,
    DaolvPeiyangAction,
    CompanionBreakthroughRequest,
    CompanionBreakthroughResult,
    CompanionCultivationConflictError,
    CompanionCultivationFeatureError,
    CompanionCultivationView,
    CompanionLawRequest,
    CompanionLawResult,
)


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
        self._copy: Mapping[str, object] = {}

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
        dataset = self._data.dataset("培养展示")
        self._copy = require_mapping(
            dataset.get("文本"), "玩法/修行/人物培养/展示/文本.json"
        )
        require_mapping(self._copy.get("道侣"), "培养文本.道侣")
        require_mapping(self._copy.get("突破"), "培养文本.突破")
        require_mapping(self._copy.get("覆炼"), "培养文本.覆炼")
        buttons = self._copy.get("按钮") or ()
        self._format_actions = tuple(
            DaolvPeiyangAction(
                str(row["编号"]),
                str(row["名称"]),
                str(row["命令"]),
                str(row["行为"]),
                str(row["样式"]),
            )
            for row in buttons
            if isinstance(row, Mapping)
            and str(row.get("编号") or "").startswith("daolv_peiyang.")
        )
        self._initialized = True

    def format_actions(self) -> tuple[DaolvPeiyangAction, ...]:
        """格式与提示类回执的动作：只给本组件的「查看帮助」。"""

        return self._format_actions

    def copy(self, section: str, key: str) -> str:
        self._require_initialized()
        value = require_mapping(self._copy.get(section), f"培养文本.{section }").get(
            key
        )
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError(f"培养展示缺少文本：{section }.{key }")
        return value.strip()

    async def inspect(self, game_user_id: str) -> CompanionCultivationView:
        self._require_initialized()
        try:
            active = await self._companion.active_instance(game_user_id)
            definition = self._companion.definition(active.instance.companion_id)
            realm = self._growth.realm(active.instance.realm_id)
            weapon_stage_definition = self._forging.stage_by_name(
                active.instance.weapon_stage
            )
            weapon_stage = weapon_stage_definition.name
            open_law_slots = weapon_stage_definition.open_law_slots
            return CompanionCultivationView(
                definition,
                active.instance,
                realm.name,
                weapon_stage,
                open_law_slots,
                tuple(
                    (
                        category,
                        tuple(
                            str(self._data.entity(category, content_id).get("名称"))
                            for content_id in content_ids
                        ),
                    )
                    for category, content_ids in active.instance.cultivation.items()
                ),
                tuple(
                    (
                        slot,
                        str(self._data.entity("器律", law_id).get("名称")),
                    )
                    for slot, law_id in enumerate(active.instance.weapon_laws, start=1)
                    if law_id is not None
                ),
                self._growth.experience_required(active.instance.level),
                self._forging.weapon_experience_required(active.instance.weapon_level),
                breakthrough=await self.breakthrough_offer(game_user_id),
            )
        except (CompanionStateError, CompanionCultivationError, ValueError) as exc:
            raise CompanionCultivationFeatureError(str(exc)) from exc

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
            raise CompanionCultivationFeatureError("突破丹参数必须是文本")
        medicine = self._resolve_item(request.medicine, "丹药") if request.medicine.strip() else None
        medicine_id = medicine.item_id if medicine is not None else ""
        medicine_name = medicine.name if medicine is not None else ""
        committed = await self._database.committed_transaction(
            request.game_user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "道侣突破":
                raise CompanionCultivationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "道侣突破回执")
            if not ("道侣编号" in payload and "道侣名称" in payload and "突破后境界" in payload and "丹药编号" in payload and "丹药名称" in payload and "丹药品级" in payload):
                raise CompanionCultivationConflictError("道侣突破回执字段不完整")
            if payload["丹药编号"] != medicine_id:
                raise CompanionCultivationConflictError("请求编号已经用于其他突破")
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
                "道侣或纳戒已经变化，请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            raise CompanionCultivationConflictError("请求编号已经用于其他操作") from exc
        except (
            AssetStateError,
            CompanionCultivationError,
            CompanionStateError,
            InventoryChangeError,
            GrowthError,
        ) as exc:
            if await self._database.committed_transaction(request.game_user_id, request.request_id) is not None:
                return await self.breakthrough(request)
            raise CompanionCultivationFeatureError(str(exc)) from exc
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
                "道侣武器或器藏已经变化，请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            raise CompanionCultivationConflictError("请求编号已经用于其他操作") from exc
        except (AssetStateError, CompanionCultivationError, CompanionStateError) as exc:
            raise CompanionCultivationFeatureError(str(exc)) from exc
        return CompanionLawResult(
            view, plan.law_name, plan.slot, receipt.replayed,
            plan.companion_id, self._companion.definition(plan.companion_id).name,
        )

    async def _lowest_inventory_stack(
        self, game_user_id: str, item_id: str
    ) -> InventoryStack:
        stacks = await self._assets.inventory_stacks(game_user_id, item_id)
        if not stacks:
            raise CompanionCultivationFeatureError("纳戒中没有该丹药")
        return stacks[0]

    def _resolve_item(self, identifier: str, category: str) -> ItemDetail:
        try:
            item = self._items.inspect_entity(identifier)
        except ItemCatalogError as exc:
            raise CompanionCultivationFeatureError(str(exc)) from exc
        if item.category != category:
            raise CompanionCultivationFeatureError(f"该物品不是{category }")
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
