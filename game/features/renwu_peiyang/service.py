"""人物培养的事务编排。"""

from __future__ import annotations

from game.core.asset import (
    InventoryStack,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryChangeError,
)

from collections.abc import Mapping

from game.core.character import (
    CharacterCultivationError,
    CharacterService,
    CharacterStateError,
)
from game.core.data import JsonDataError, JsonDataService
from game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from game.core.forging import ForgingService
from game.core.growth import GrowthService
from game.core.innate_treasure import (
    InnateTreasureActivation,
    InnateTreasureService,
)
from game.core.item_catalog import ItemCatalogError, ItemCatalogService
from game.core.medicine import MedicineError, MedicineService
from game.features.presentation import require_mapping

from .contracts import (
    BreakthroughCandidate,
    BreakthroughOffer,
    PeiyangAction,
    CharacterBreakthroughRequest,
    CharacterBreakthroughResult,
    CharacterCultivationConflictError,
    CharacterCultivationFeatureError,
    CharacterEquipRequest,
    CharacterEquipResult,
    CharacterLawRequest,
    CharacterLawResult,
    CharacterUseTarget,
)


class CharacterCultivationFeature:
    """组合核心服务完成人物培养，不拥有角色状态。"""

    def __init__(
        self,
        data: JsonDataService,
        character: CharacterService,
        assets: AssetService,
        items: ItemCatalogService,
        medicine: MedicineService,
        growth: GrowthService,
        forging: ForgingService,
        database: DatabaseService,
        innate_treasure: InnateTreasureService,
    ) -> None:
        self._data = data
        self._character = character
        self._assets = assets
        self._items = items
        self._medicine = medicine
        self._growth = growth
        self._forging = forging
        self._database = database
        self._innate_treasure = innate_treasure
        self._initialized = False
        self._copy: Mapping[str, object] = {}
        self._format_actions: tuple[PeiyangAction, ...] = ()

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("人物培养玩法微服务已经初始化")
        for ready, label in (
            (self._character.status().initialized, "角色核心"),
            (self._assets.status().initialized, "资产核心"),
            (self._items.status().initialized, "物品核心"),
            (self._medicine.status().initialized, "丹药核心"),
            (self._growth.status().initialized, "成长核心"),
            (self._forging.status().initialized, "炼器核心"),
            (self._database.status().initialized, "数据库核心"),
            (self._innate_treasure.status().initialized, "先天灵宝核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label}必须先于人物培养玩法启动")
        dataset = self._data.dataset("培养展示")
        self._copy = require_mapping(dataset.get("文本"), "玩法/培养/展示/文本.json")
        buttons = self._copy.get("按钮") or ()
        self._format_actions = tuple(
            PeiyangAction(
                str(row["编号"]), str(row["名称"]), str(row["命令"]),
                str(row["行为"]), str(row["样式"]),
            )
            for row in buttons
            if isinstance(row, Mapping)
            and str(row.get("编号") or "").startswith("peiyang.")
        )
        require_mapping(self._copy.get("装配"), "培养文本.装配")
        require_mapping(self._copy.get("突破"), "培养文本.突破")
        require_mapping(self._copy.get("覆炼"), "培养文本.覆炼")
        self._initialized = True

    def format_actions(self) -> tuple[PeiyangAction, ...]:
        """格式与提示类回执的动作：只给「查看帮助」。"""

        return self._format_actions


    def copy(self, section: str, key: str) -> str:
        self._require_initialized()
        value = require_mapping(self._copy.get(section), f"培养文本.{section}").get(key)
        if not isinstance(value, str) or not value.strip():
            raise RuntimeError(f"培养展示缺少文本：{section}.{key}")
        return value.strip()

    async def breakthrough_offer(self, user_id: str) -> BreakthroughOffer:
        """能不能突破、下一境界是什么、本境界有哪些突破丹可用。

        规则（满级／下一境界／是否已突破）问角色核心，候选丹药问丹药核心——两边都是数据驱动，
        这一层只把两半拼成一份给卡片，不写死任何编号或境界名。
        """

        try:
            preview = await self._character.breakthrough_preview(user_id)
        except (CharacterStateError, CharacterCultivationError, ValueError) as exc:
            raise CharacterCultivationFeatureError(str(exc)) from exc
        if not preview.can_breakthrough:
            return BreakthroughOffer(preview)
        medicines = self._medicine.breakthrough_medicines(preview.next_realm_id)
        return BreakthroughOffer(
            preview,
            tuple(
                BreakthroughCandidate(one.medicine_id, one.name, one.permanent)
                for one in medicines
            ),
        )

    async def resolve_use_target(
        self, user_id: str, identifier: str
    ) -> CharacterUseTarget:
        """把玩家写的名字/编号解析成一件可使用的构筑与可用位置。"""

        self._require_initialized()
        try:
            detail = self._items.inspect_entity(identifier)
        except ItemCatalogError as exc:
            raise CharacterCultivationFeatureError(str(exc)) from exc
        if detail.category not in {"功法", "真意", "气机", "器律"}:
            raise CharacterCultivationFeatureError(
                self.copy("使用", "未接入").format_map({"名称": detail.name})
            )
        try:
            profile = await self._character.profile(user_id)
        except (CharacterStateError, CharacterCultivationError) as exc:
            raise CharacterCultivationFeatureError(str(exc)) from exc
        if detail.category == "器律":
            slots = tuple(range(1, profile.weapon.open_law_slots + 1))
        else:
            counts = dict(profile.cultivation_slots)
            slots = tuple(range(1, counts.get(detail.category, 0) + 1))
        if not slots:
            raise CharacterCultivationFeatureError(
                self.copy("使用", "无位置").format_map({"类别": detail.category})
            )
        return CharacterUseTarget(
            detail.item_id, detail.name, detail.category, slots
        )

    async def use(
        self,
        user_id: str,
        request_id: str,
        target: CharacterUseTarget,
        grade: str,
        slot: int,
    ) -> CharacterEquipResult | CharacterLawResult:
        """按构筑类别执行使用；位置校验只在这里做一次。"""

        if slot not in target.slots:
            raise CharacterCultivationFeatureError(
                self.copy("使用", "位置不可用").format_map({"位置": slot})
            )
        if target.category == "器律":
            return await self.forge_law(
                CharacterLawRequest(user_id, request_id, target.item_id, slot)
            )
        if not str(grade or "").strip():
            raise CharacterCultivationFeatureError(self.copy("使用", "缺品级"))
        return await self.equip(
            CharacterEquipRequest(
                user_id,
                request_id,
                target.category,
                target.item_id,
                grade,
                slot,
            )
        )

    async def equip(self, request: CharacterEquipRequest) -> CharacterEquipResult:
        self._require_initialized()
        content_id = self._resolve_entity(request.category, request.content)
        committed = await self._database.committed_transaction(
            request.user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "人物装配":
                raise CharacterCultivationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "人物装配回执")
            if (
                str(payload.get("类别") or "") != request.category
                or str(payload.get("编号") or "") != content_id
                or str(payload.get("品级") or "") != request.grade
                or int(payload.get("槽位") or 0) != request.slot
            ):
                raise CharacterCultivationConflictError("请求编号已经用于其他装配")
            try:
                profile = await self._character.profile(request.user_id)
            except CharacterStateError as exc:
                raise CharacterCultivationFeatureError(str(exc)) from exc
            content_name = str(payload.get("名称") or "").strip()
            if not content_name:
                content_name = self._entity_name(request.category, content_id)
            return CharacterEquipResult(
                profile,
                request.category,
                request.slot,
                content_name,
                True,
                _activation_from(payload.get("灵宝")),
            )
        try:
            plan = await self._character.plan_equip(
                request.user_id,
                category=request.category,
                content_id=content_id,
                grade_id=request.grade,
                slot=request.slot,
            )
            operations = list(
                ((plan.reserve_operation,) if plan.reserve_operation else ())
                + (plan.operation,)
            )
            activation: InnateTreasureActivation | None = None
            if plan.category in {"真意", "气机"} and plan.replaced_content_id:
                treasure_effect = await self._innate_treasure.effect(
                    request.user_id, "真意气机替换"
                )
                if treasure_effect is not None:
                    treasure, effect = treasure_effect
                    if effect.ability == "保留被替换资粮":
                        returned = await self._assets.plan_cultivation_reserve_change(
                            request.user_id,
                            category=plan.category,
                            content_id=plan.replaced_content_id,
                            grade_id=plan.replaced_grade_id,
                            quantity_delta=1,
                        )
                        operations.append(returned.operation)
                        activation = InnateTreasureActivation(
                            treasure.treasure_id,
                            treasure.name,
                            treasure.authority,
                            f"返还被替换的{returned.stack.grade.name}{returned.stack.name} × 1",
                        )
            receipt = await self._database.commit(
                TransactionCommand(
                    request.user_id,
                    request.request_id,
                    "人物装配",
                    tuple(operations),
                    {
                        "类别": plan.category,
                        "编号": plan.content_id,
                        "品级": plan.grade_id,
                        "槽位": plan.slot,
                        "名称": plan.content_name,
                        "灵宝": _activation_value(activation),
                    },
                )
            )
            profile = await self._character.profile(request.user_id)
        except StateConflictError as exc:
            raise CharacterCultivationConflictError(
                "人物修行槽或修行资粮已经变化，请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            raise CharacterCultivationConflictError("请求编号已经用于其他操作") from exc
        except (AssetStateError, CharacterCultivationError, CharacterStateError) as exc:
            raise CharacterCultivationFeatureError(str(exc)) from exc
        return CharacterEquipResult(
            profile, plan.category, plan.slot, plan.content_name, receipt.replayed
            , activation
        )

    async def breakthrough(
        self, request: CharacterBreakthroughRequest
    ) -> CharacterBreakthroughResult:
        self._require_initialized()
        medicine_id = self._resolve_medicine(request.medicine)
        committed = await self._database.committed_transaction(
            request.user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "人物突破":
                raise CharacterCultivationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "人物突破回执")
            if str(payload.get("丹药编号") or "") != medicine_id:
                raise CharacterCultivationConflictError("请求编号已经用于其他突破")
            try:
                profile = await self._character.profile(request.user_id)
            except CharacterStateError as exc:
                raise CharacterCultivationFeatureError(str(exc)) from exc
            return CharacterBreakthroughResult(
                profile,
                self._medicine_name(medicine_id),
                str(payload.get("丹药品级") or ""),
                str(payload.get("突破后境界") or profile.realm_name),
                True,
                _activation_from(payload.get("灵宝")),
            )
        try:
            stack = await self._lowest_inventory_stack(
                request.user_id, medicine_id
            )
            activation: InnateTreasureActivation | None = None
            permanent_ratio = 0.0
            treasure_effect = await self._innate_treasure.effect(
                request.user_id, "人物突破"
            )
            if treasure_effect is not None:
                treasure, effect = treasure_effect
                if effect.ability == "提高永久属性":
                    permanent_ratio = float(effect.values["比例"])
            character_plan = await self._character.plan_breakthrough(
                request.user_id,
                medicine_id=medicine_id,
                permanent_attribute_ratio=permanent_ratio,
                permanent_attribute_multiplier=float(stack.grade.ability_multiplier),
            )
            if permanent_ratio and character_plan.permanent_attributes:
                activation = InnateTreasureActivation(
                    treasure.treasure_id,
                    treasure.name,
                    treasure.authority,
                    "突破永久属性提高，且每项最低增加1点",
                )
            inventory_plan = await self._assets.plan_inventory_changes(
                request.user_id,
                (InventoryAdjustment(medicine_id, stack.grade.grade_id, -1),),
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    request.user_id,
                    request.request_id,
                    "人物突破",
                    inventory_plan.operations + (character_plan.operation,),
                    {
                        "丹药编号": medicine_id,
                        "丹药品级": stack.grade.name,
                        "突破后境界": character_plan.realm_name_after,
                        "灵宝": _activation_value(activation),
                    },
                )
            )
            profile = await self._character.profile(request.user_id)
        except StateConflictError as exc:
            raise CharacterCultivationConflictError(
                "人物或纳戒已经变化，请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            raise CharacterCultivationConflictError("请求编号已经用于其他操作") from exc
        except (
            AssetStateError,
            CharacterCultivationError,
            CharacterStateError,
            InventoryChangeError,
        ) as exc:
            raise CharacterCultivationFeatureError(str(exc)) from exc
        return CharacterBreakthroughResult(
            profile,
            self._medicine_name(medicine_id),
            stack.grade.name,
            character_plan.realm_name_after,
            receipt.replayed,
            activation,
        )

    async def forge_law(self, request: CharacterLawRequest) -> CharacterLawResult:
        self._require_initialized()
        law_id = self._resolve_entity("器律", request.law)
        committed = await self._database.committed_transaction(
            request.user_id, request.request_id
        )
        if committed is not None:
            if committed.receipt.business_type != "人物覆炼":
                raise CharacterCultivationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "人物覆炼回执")
            if (
                str(payload.get("器律编号") or "") != law_id
                or int(payload.get("孔位") or 0) != request.slot
            ):
                raise CharacterCultivationConflictError("请求编号已经用于其他覆炼")
            try:
                profile = await self._character.profile(request.user_id)
            except CharacterStateError as exc:
                raise CharacterCultivationFeatureError(str(exc)) from exc
            law_name = str(payload.get("器律名称") or "").strip()
            if not law_name:
                law_name = self._entity_name("器律", law_id)
            return CharacterLawResult(profile, law_name, request.slot, True)
        try:
            character_plan = await self._character.plan_weapon_law(
                request.user_id, law_id=law_id, slot=request.slot
            )
            reserve_plan = await self._assets.plan_law_reserve_consumption(
                request.user_id, law_id
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    request.user_id,
                    request.request_id,
                    "人物覆炼",
                    (reserve_plan.operation, character_plan.operation),
                    {
                        "器律编号": law_id,
                        "器律名称": character_plan.law_name,
                        "孔位": request.slot,
                    },
                )
            )
            profile = await self._character.profile(request.user_id)
        except StateConflictError as exc:
            raise CharacterCultivationConflictError(
                "本命武器或器藏已经变化，请重试"
            ) from exc
        except IdempotencyConflictError as exc:
            raise CharacterCultivationConflictError("请求编号已经用于其他操作") from exc
        except (AssetStateError, CharacterCultivationError, CharacterStateError) as exc:
            raise CharacterCultivationFeatureError(str(exc)) from exc
        return CharacterLawResult(
            profile, character_plan.law_name, character_plan.slot, receipt.replayed
        )

    async def _lowest_inventory_stack(self, user_id: str, item_id: str) -> InventoryStack:
        stacks = await self._assets.inventory_stacks(user_id, item_id)
        if not stacks:
            raise CharacterCultivationFeatureError("纳戒中没有该丹药")
        return stacks[0]

    def _resolve_medicine(self, identifier: str) -> str:
        """突破丹按丹药核心解析：基础物品目录里没有丹药这一类。"""

        try:
            return self._medicine.resolve(identifier)
        except MedicineError as exc:
            raise CharacterCultivationFeatureError(str(exc)) from exc

    def _medicine_name(self, medicine_id: str) -> str:
        value = self._data.entity("丹药", medicine_id)
        name = value.get("名称")
        return str(name).strip() if name else medicine_id

    def _entity_name(self, section: str, entity_id: str) -> str:
        try:
            value = self._data.entity(section, entity_id)
        except JsonDataError:
            return entity_id
        return str(value.get("名称") or entity_id).strip()

    def _resolve_entity(self, section: str, identifier: str) -> str:
        query = str(identifier or "").strip()
        if not query:
            raise CharacterCultivationFeatureError(f"{section}编号或名称不能为空")
        try:
            self._data.entity(section, query)
        except JsonDataError:
            try:
                table = self._data.entities(section)
            except JsonDataError:
                # 类别本身不存在时，别把核心异常抛给玩家；这层的展示数据里有话。
                raise CharacterCultivationFeatureError(
                    self.copy("错误", "未知类别").format(name=section)
                ) from None
            matches = tuple(
                entity_id
                for entity_id, value in table.items()
                if str(value.get("名称") or "").strip() == query
            )
            if len(matches) != 1:
                raise CharacterCultivationFeatureError(
                    f"未找到唯一{section}：{query}"
                ) from None
            return matches[0]
        return query

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("人物培养玩法微服务尚未初始化")


def _activation_value(value: InnateTreasureActivation | None) -> Mapping[str, str] | None:
    if value is None:
        return None
    return {
        "编号": value.treasure_id,
        "名称": value.name,
        "权柄": value.authority,
        "说明": value.summary,
    }


def _activation_from(value: object) -> InnateTreasureActivation | None:
    if not isinstance(value, Mapping):
        return None
    treasure_id = str(value.get("编号") or "").strip()
    name = str(value.get("名称") or "").strip()
    authority = str(value.get("权柄") or "").strip()
    summary = str(value.get("说明") or "").strip()
    if not all((treasure_id, name, authority, summary)):
        return None
    return InnateTreasureActivation(treasure_id, name, authority, summary)


__all__ = ["CharacterCultivationFeature"]
