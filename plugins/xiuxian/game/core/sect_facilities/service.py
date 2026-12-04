"""解释本宗芥子空间建筑规则，并原子完成产出。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from plugins.xiuxian.game.core.alchemy import AlchemyService
from plugins.xiuxian.game.core.asset import (
    AssetService,
    AssetStateError,
    InventoryAdjustment,
    InventoryInsufficientError,
)
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    positive_int,
    nonempty_text,
    strict_text,
    nonnegative_int,
)
from plugins.xiuxian.game.core.crafting import entity_name
from plugins.xiuxian.game.core.pagination import page_window
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    SharedConstraintError,
    StateConflictError,
    TransactionCommand,
    DatabaseMutation,
    StateAddress,
    StateMutation,
    LocationMutation,
    SharedEntityMutation,
    SharedMemberMutation,
)
from plugins.xiuxian.game.core.forging import ForgingService
from plugins.xiuxian.game.core.formation import FormationService
from plugins.xiuxian.game.core.item_catalog import MATERIAL_CATEGORY_SET
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.sect import SectMember, SectService
from plugins.xiuxian.game.core.sect_assets import (
    CraftAssetRequest,
    ContributionTreasure,
    SectAssetError,
    SectAssetService,
    SectProductGain,
)
from plugins.xiuxian.game.core.sect_progress import SectProgressService
from plugins.xiuxian.game.core.world import CRAFT_KINDS
from plugins.xiuxian.game.core.player_state import PlayerStateConflictError, PlayerStateService, PlayerStateError

from ..service_base import InitializedService
from .contracts import (
    SectAlchemyPreview,
    SectCraftResult,
    SectFacility,
    SectFacilityEntry,
    SectFacilityError,
    SectFacilityContext,
    CraftRequest,
    PageSlice,
    SectFacilityPage,
    SectFacilityStatus,
    SectForgingPreview,
    SectFormationPreview,
)

_FACILITY_TYPES = CRAFT_KINDS


class SectFacilityService(InitializedService):
    """宗门建筑规则与生产事务的唯一核心，城镇设施不经过此核心。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService | None = None,
        sect: SectService | None = None,
        assets: SectAssetService | None = None,
        asset: AssetService | None = None,
        alchemy: AlchemyService | None = None,
        forging: ForgingService | None = None,
        formation: FormationService | None = None,
        location: LocationService | None = None,
        progress: SectProgressService | None = None,
        player_state: PlayerStateService | None = None,
    ) -> None:
        super().__init__(
            "炼制核心尚未初始化",
            "炼制核心已经初始化",
        )
        self._data = data
        self._database = database
        self._sect = sect
        self._sect_assets = assets
        self._asset = asset
        self._alchemy = alchemy
        self._forging = forging
        self._formation = formation
        self._location = location
        self._progress = progress
        self._player_state = player_state
        self._guard_rules: dict[str, str] = {}
        self._special_cost = 0
        self._facilities: dict[str, SectFacility] = {}
        self._base_cost: dict[str, int] = {}
        self._grade_multiplier: dict[str, int] = {}
        self._grade_names: tuple[str, ...] = ()
        self._stage_multiplier: dict[str, int] = {}
        self._page_limit = 0

    def initialize(self) -> SectFacilityStatus:
        self._require_uninitialized()
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于炼制核心启动")
        self._page_limit = self._data.page_limit()
        costs = self._data.dataset("灵石消耗").get("灵石消耗")
        base = require_mapping(costs.get("基础"), "炼制.灵石消耗.基础")
        self._base_cost = {
            kind: positive_int(base.get(kind), f"炼制.灵石消耗.基础.{kind}")
            for kind in _FACILITY_TYPES
        }
        grade_rows = self._data.dataset("基础定义").get("品级")
        if not isinstance(grade_rows, Sequence) or isinstance(grade_rows, (str, bytes)):
            raise JsonDataError("品级.json 必须是数组")
        self._grade_multiplier = {}
        grade_orders: dict[str, int] = {}
        for index, raw in enumerate(grade_rows):
            row = require_mapping(raw, f"品级[{index}]")
            name = nonempty_text(row.get("名称"), f"品级[{index}].名称")
            if name in self._grade_multiplier:
                raise JsonDataError(f"品级名称重复:{name}")
            self._grade_multiplier[name] = positive_int(
                row.get("宗门炼制倍率"), f"品级[{index}].宗门炼制倍率"
            )
            grade_orders[name] = positive_int(
                row.get("阶序"), f"品级[{index}].阶序"
            )
        self._grade_names = tuple(
            sorted(grade_orders, key=grade_orders.__getitem__)
        )
        self._stage_multiplier = _positive_map(
            costs.get("器阶倍率"), "炼制.灵石消耗.器阶倍率"
        )
        # 支持品级不再由建筑文件另抄清单：炼器取器阶全表，炼丹/炼阵取品级全表。
        building_sources = {
            "炼器": ("百炼堂规则", "百炼堂"),
            "炼丹": ("丹鼎阁规则", "丹鼎阁"),
            "炼阵": ("演阵台规则", "演阵台"),
        }
        for facility_type in _FACILITY_TYPES:
            dataset, key = building_sources[facility_type]
            value = require_mapping(
                self._data.dataset(dataset).get(key),
                f"炼制.建筑.{facility_type}",
            )
            self._guard_rules[facility_type] = strict_text(
                value.get("状态守卫"), f"{key}.状态守卫"
            )
            if facility_type == "炼丹":
                self._special_cost = nonnegative_int(
                    value.get("特殊丹灵石消耗"), "丹鼎阁.特殊丹灵石消耗"
                )
            supported = (
                tuple(stage.name for stage in self._forging.stages())
                if facility_type == "炼器"
                else self._grade_names
            )
            self._facilities[facility_type] = SectFacility(
                facility_type,
                nonempty_text(value.get("名称"), f"炼制.建筑.{facility_type}.名称"),
                nonempty_text(value.get("范围"), f"炼制.建筑.{facility_type}.范围"),
                supported,
            )
        settlement = require_mapping(
            self._data.dataset("结算").get("结算"), "炼制.结算"
        )
        if settlement.get("失败") != "不扣灵石,不扣材料,不产出":
            raise JsonDataError("炼制失败必须不扣灵石,不扣材料,不产出")
        self._initialized = True
        return self.status()

    def status(self) -> SectFacilityStatus:
        return SectFacilityStatus(self._initialized, tuple(self._facilities.values()))

    def facility(self, facility_type: str) -> SectFacility:
        self._require_initialized()
        try:
            return self._facilities[str(facility_type).strip()]
        except KeyError as exc:
            raise SectFacilityError("未知炼制") from exc

    def cost(self, facility_type: str, grade_or_stage: str) -> int:
        self._require_initialized()
        facility = self.facility(facility_type)
        key = str(grade_or_stage or "").strip()
        if key not in facility.supported_grades:
            raise SectFacilityError("该建筑不支持此品级或器阶", reason="设施品级受限")
        multiplier = (
            self._stage_multiplier.get(key)
            if facility_type == "炼器"
            else self._grade_multiplier.get(key)
        )
        if multiplier is None:
            raise SectFacilityError("设施消耗规则缺少对应品级或器阶")
        return self._base_cost[facility_type] * multiplier

    async def in_cave(self, game_user_id: str) -> bool:
        self._require_runtime()
        member = await self._sect.membership(game_user_id)
        if member is None:
            return False
        sect = await self._sect.sect(member.sect_id)
        current = await self._location.current(game_user_id)
        return (
            sect is not None
            and current.space_type == "芥子空间"
            and current.space_id == sect.space_id
        )

    async def forging_page(
        self, game_user_id: str, stage: str = "", page: int = 1
    ) -> SectFacilityPage:
        context = await self._context(game_user_id)
        member, entries, stones = context.member, context.entries, context.stones
        facility = self.facility("炼器")
        if not stage:
            values = tuple(
                SectFacilityEntry(
                    name,
                    name,
                    len(self._forging.laws(name)),
                    True,
                )
                for name in self._forging.law_stages()
            )
            return SectFacilityPage(facility, member.role, stones, "总览", values)
        laws = self._forging.laws(stage)
        slice_ = _paginate(laws, page, self._page_limit)
        current, total, selected = slice_.current, slice_.page_count, slice_.values
        values = tuple(
            SectFacilityEntry(
                law.law_id,
                law.name,
                len(law.materials),
                self._forging.assess(law.law_id, entries).can_forge,
            )
            for law in selected
        )
        return SectFacilityPage(
            facility, member.role, stones, stage, values, current, total
        )

    def alchemy_categories(self) -> tuple[str, ...]:
        """丹房可炼的分类：成员与顺序由炼丹核心从编号前缀表派生。"""

        return self._alchemy.categories()

    async def alchemy_page(
        self, game_user_id: str, category: str = "", page: int = 1
    ) -> SectFacilityPage:
        context = await self._context(game_user_id)
        member, entries, stones = context.member, context.entries, context.stones
        facility = self.facility("炼丹")
        if not category:
            values = tuple(
                SectFacilityEntry(
                    name,
                    name,
                    len(self._alchemy.recipes(name)),
                    True,
                )
                for name in self._alchemy.categories()
            )
            return SectFacilityPage(facility, member.role, stones, "总览", values)
        recipes = self._alchemy.recipes(category)
        slice_ = _paginate(recipes, page, self._page_limit)
        current, total, selected = slice_.current, slice_.page_count, slice_.values
        values = tuple(
            SectFacilityEntry(
                recipe.medicine_id,
                recipe.medicine_name,
                len(recipe.materials),
                self._alchemy.assess(recipe.recipe_id, entries).can_refine,
            )
            for recipe in selected
        )
        return SectFacilityPage(
            facility, member.role, stones, category, values, current, total
        )

    def formation_investment_grade(self) -> str:
        return self._formation.unbounded_grade_name()

    async def formation_page(
        self, game_user_id: str, page: int = 1
    ) -> SectFacilityPage:
        context = await self._context(game_user_id)
        member, stones = context.member, context.stones
        facility = self.facility("炼阵")
        slice_ = _paginate(self._formation.formations(), page, self._page_limit)
        current, total, selected = slice_.current, slice_.page_count, slice_.values
        values = tuple(
            SectFacilityEntry(
                formation.formation_id,
                formation.name,
                0,
                True,
                tuple(
                    entity_name(self._data, item_id)
                    for item_id in self._data.entity("阵法", formation.formation_id)["阵核"]
                ),
            )
            for formation in selected
        )
        return SectFacilityPage(
            facility, member.role, stones, "阵法", values, current, total
        )

    async def preview_forging(
        self, game_user_id: str, identifier: str
    ) -> SectForgingPreview:
        context = await self._context(game_user_id)
        assessment = self._forging.assess(identifier, context.entries)
        cost = self.cost("炼器", assessment.law.stage)
        return await self._preview(
            "炼器", context, cost, SectForgingPreview, assessment
        )

    async def preview_alchemy(
        self, game_user_id: str, identifier: str, grade: str = "黄品"
    ) -> SectAlchemyPreview:
        context = await self._context(game_user_id)
        assessment = self._alchemy.assess(
            identifier,
            context.entries,
            grade,
            maximum_grade=self.facility("炼丹").supported_grades[-1],
        )
        cost = (
            self.cost("炼丹", assessment.medicine_grade_name)
            if assessment.medicine_grade_id
            else self._special_cost
        )
        return await self._preview(
            "炼丹", context, cost, SectAlchemyPreview, assessment
        )

    async def preview_formation(
        self,
        game_user_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
    ) -> SectFormationPreview:
        context = await self._context(game_user_id)
        assessment = self._formation.assess(
            identifier,
            grade,
            context.entries,
            investments,
            maximum_grade=self.facility("炼阵").supported_grades[-1],
        )
        grade_key = str(assessment.grade_name)
        if not grade_key.endswith("品"):
            grade_key = f"{grade_key}品"
        cost = self.cost("炼阵", grade_key)
        if grade_key == "圣品":
            cost += sum(item.required for item in assessment.requirements) * 1_000
        return await self._preview(
            "炼阵", context, cost, SectFormationPreview, assessment
        )

    async def _preview(
        self,
        facility_type: str,
        context: SectFacilityContext,
        cost: int,
        preview_type: type,
        assessment: object,
    ) -> object:
        """三种炼制预览共用的头尾：打宗门折扣，再按同一顺序装配回执。"""

        cost = await self._discounted_cost(context.member.sect_id, cost)
        return preview_type(
            self.facility(facility_type),
            context.member.role,
            context.stones,
            cost,
            assessment,
        )

    async def _discounted_cost(self, sect_id: str, cost: int) -> int:
        if not cost or self._progress is None:
            return cost
        snapshot = await self._progress.snapshot(sect_id)
        return max(1, int(cost * snapshot.facility_cost_multiplier))

    async def forge(
        self, game_user_id: str, request_id: str, identifier: str
    ) -> SectCraftResult:
        return await self._craft(CraftRequest(game_user_id, request_id, "炼器", identifier))

    async def replay_craft(
        self,
        game_user_id: str,
        request_id: str,
        kind: str,
        identifier: str,
        grade: str = "",
        investments: Mapping[str, int] | None = None,
    ) -> SectCraftResult | None:
        """命令先回放，避免当前材料、位置或资格挡住已成功结果。"""
        self._require_runtime()
        self.facility(kind)
        return await self._replay(
            game_user_id,
            request_id,
            "宗门" + kind,
            _request_spec(identifier, grade, investments),
        )

    async def refine(
        self, game_user_id: str, request_id: str, identifier: str, grade: str = "黄品"
    ) -> SectCraftResult:
        return await self._craft(CraftRequest(
            game_user_id, request_id, "炼丹", identifier, grade,
        ))

    async def form(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
    ) -> SectCraftResult:
        return await self._craft(CraftRequest(
            game_user_id, request_id, "炼阵", identifier, grade, investments,
        ))

    async def _craft(self, craft: CraftRequest) -> SectCraftResult:
        user, request, kind = craft.user, craft.request, craft.kind
        identifier, grade, investments = (
            craft.identifier, craft.grade, craft.investments,
        )
        self._require_runtime()
        spec = _request_spec(identifier, grade, investments)
        business = "宗门" + kind
        replay = await self._replay(user, request, business, spec)
        if replay is not None:
            return replay
        try:
            member, guards = await self._craft_guards(user, kind)
            if kind == "炼器":
                preview = await self.preview_forging(user, identifier)
                assessment = preview.assessment
                if not assessment.can_forge:
                    raise SectFacilityError("兽宝和灵矿不足以炼成该器律", reason="材料不足")
                materials = assessment.beast_materials + assessment.mineral_materials
                product = SectProductGain("器律", assessment.law.law_id)
                name, output_grade = assessment.law.name, assessment.law.stage
            elif kind == "炼丹":
                preview = await self.preview_alchemy(user, identifier, grade)
                assessment = preview.assessment
                if not assessment.can_refine:
                    raise SectFacilityError("材料不足以炼成该丹药", reason="材料不足")
                materials = assessment.materials
                product = SectProductGain(
                    "丹药", assessment.recipe.medicine_id, assessment.medicine_grade_id
                )
                name, output_grade = (
                    assessment.recipe.medicine_name,
                    assessment.medicine_grade_name,
                )
            else:
                preview = await self.preview_formation(
                    user, identifier, grade, investments
                )
                assessment = preview.assessment
                if not assessment.can_form:
                    raise SectFacilityError("兽宝,灵矿和灵植不足以炼成该阵法", reason="材料不足")
                materials = assessment.materials
                actual = tuple(
                    (row.category, row.required) for row in assessment.requirements
                )
                product = SectProductGain(
                    "阵法",
                    assessment.formation.formation_id,
                    assessment.grade_id,
                    materials=actual if assessment.grade_id == "05" else (),
                    instance_key=request if assessment.grade_id == "05" else "",
                )
                name, output_grade = assessment.formation.name, assessment.grade_name
            inventory = await self._asset.plan_inventory_changes(
                user,
                tuple(
                    InventoryAdjustment(row.item_id, row.grade_id, -row.quantity)
                    for row in materials
                ),
            )
            plan = await self._sect_assets.plan_craft(CraftAssetRequest(
                game_user_id=user,
                sect_id=member.sect_id,
                spirit_stones=preview.spirit_stone_cost,
                materials=materials,
                product=product,
            ))
            payload = {
                "设施": {
                    "类型": preview.facility.facility_type,
                    "名称": preview.facility.name,
                    "范围": preview.facility.scope,
                    "支持品级": list(preview.facility.supported_grades),
                },
                "请求": spec,
                "宗门编号": member.sect_id,
                "产出编号": product.content_id,
                "产出名称": name,
                "品级或器阶": output_grade,
                "灵石消耗": preview.spirit_stone_cost,
                "个人灵石余量": plan.spirit_stones_after,
                "贡献": plan.contribution,
                "先天灵宝": _activation_payload(plan.treasure_activation),
            }
            state_guards = tuple(
                row for row in guards if isinstance(row, StateMutation)
            )
            others = tuple(row for row in guards if not isinstance(row, StateMutation))
            operations = self._player_state.merge_guard(
                state_guards, (*inventory.operations, *plan.operations)
            )
            receipt = await self._database.commit(
                TransactionCommand(
                    user, request, business, (*operations, *others), payload
                )
            )
            if receipt.replayed:
                replay = await self._replay(user, request, business, spec)
                if replay is None:
                    raise SectFacilityError("炼制回放缺少已提交回执")
                return replay
            return _result(payload, False)
        except (
            SectAssetError,
            AssetStateError,
            PlayerStateError,
            StateConflictError,
            SharedConstraintError,
            IdempotencyConflictError,
            SectFacilityError,
        ) as exc:
            replay = await self._replay(user, request, business, spec)
            if replay is not None:
                return replay
            if isinstance(exc, SectFacilityError):
                raise
            if isinstance(exc, SectAssetError):
                raise SectFacilityError(
                    str(exc), reason=exc.reason, available=exc.available, required=exc.required,
                ) from exc
            if isinstance(exc, IdempotencyConflictError):
                reason = "请求冲突"
            elif isinstance(exc, InventoryInsufficientError):
                reason = "材料不足"
            elif isinstance(exc, (StateConflictError, SharedConstraintError, PlayerStateConflictError)):
                reason = "状态变化"
            else:
                reason = ""
            raise SectFacilityError(str(exc), reason=reason) from exc

    async def _craft_guards(
        self, user: str, kind: str
    ) -> tuple[SectMember, tuple[DatabaseMutation, ...]]:
        """先固定准入、位置、成员集合、折扣贡献与灵宝来源，后生成扣料及产出。"""
        admission = await self._player_state.plan_guard(user, self._guard_rules[kind])
        location = await self._location.current(user)
        member = await self._member_in_cave(user)
        sect = await self._database.get_shared_entity("宗门", member.sect_id)
        if sect is None:
            raise SectFacilityError("宗门已经变化,请重试", reason="状态变化")
        members = await self._sect.members(member.sect_id)
        if member not in members:
            raise SectFacilityError("宗门成员已经变化,请重试", reason="状态变化")
        snapshots = await self._database.get_many(
            tuple(
                StateAddress(row.game_user_id, "character", "main") for row in members
            )
        )
        by_user = {row.address.game_user_id: row for row in snapshots}
        if len(by_user) != len(members):
            raise SectFacilityError("宗门成员人物事实不完整")
        guards: list[DatabaseMutation] = [
            replace(row, check_only=True) for row in admission
        ]
        own_character = next(row for row in admission if row.state_type == "character")
        for row in snapshots:
            if row.address.game_user_id == user:
                if (
                    row.version != own_character.expected_version
                    or row.value != own_character.value
                ):
                    raise SectFacilityError("人物已经变化,请重试", reason="状态变化")
            else:
                guards.append(
                    StateMutation(
                        row.address.game_user_id,
                        "character",
                        "main",
                        row.value,
                        row.version,
                        check_only=True,
                    )
                )
        treasure = await self._database.get(
            StateAddress(user, "innate_treasure", "main")
        )
        guards.append(
            StateMutation(
                user,
                "innate_treasure",
                "main",
                treasure.value if treasure else None,
                treasure.version if treasure else 0,
                check_only=True,
            )
        )
        guards.append(
            SharedEntityMutation(
                "宗门", member.sect_id, sect.value, sect.version, check_only=True
            )
        )
        guards.extend(
            SharedMemberMutation(
                "宗门",
                row.game_user_id,
                row.sect_id,
                row.role,
                row.join_order,
                row.version,
                check_only=True,
            )
            for row in members
        )
        guards.append(
            LocationMutation(
                user,
                location.xy,
                location.version,
                location.space_type,
                location.space_id,
                check_only=True,
            )
        )
        return member, tuple(guards)

    async def _context(
        self, game_user_id: str
    ) -> SectFacilityContext:
        member = await self._member_in_cave(game_user_id)
        snapshot = await self._asset.snapshot(game_user_id)
        entries = tuple(
            item
            for item in snapshot.entries
            if item.category == "基础物品"
            and item.subcategory in MATERIAL_CATEGORY_SET
        )
        return SectFacilityContext(
            member, entries, await self._asset.spirit_stone_balance(game_user_id),
        )

    async def _member_in_cave(self, game_user_id: str) -> SectMember:
        self._require_runtime()
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise SectFacilityError("尚未加入宗门", reason="未入宗门")
        sect = await self._sect.sect(member.sect_id)
        current = await self._location.current(game_user_id)
        if (
            sect is None
            or current.space_type != "芥子空间"
            or current.space_id != sect.space_id
        ):
            raise SectFacilityError("只有在本宗园区才能使用炼制", reason="园区限制")
        return member

    async def _replay(
        self,
        game_user_id: str,
        request_id: str,
        business_type: str,
        request_spec: Mapping[str, object],
    ) -> SectCraftResult | None:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is None:
            return None
        payload = committed.payload
        if (
            committed.receipt.business_type != business_type
            or payload.get("请求") != request_spec
        ):
            raise SectFacilityError("请求编号已经用于其他操作或炼制参数", reason="请求冲突")
        result = _result(payload, True)
        if "宗门" + result.facility.facility_type != business_type:
            raise SectFacilityError("炼制回执设施与业务不符")
        return result

    def _require_runtime(self) -> None:
        self._require_initialized()
        if any(
            value is None
            for value in (
                self._database,
                self._sect,
                self._sect_assets,
                self._asset,
                self._alchemy,
                self._forging,
                self._formation,
                self._location,
                self._player_state,
            )
        ):
            raise RuntimeError("炼制核心没有装配生产依赖")


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or not value
        or any(not str(item).strip() for item in value)
    ):
        raise JsonDataError(f"{label}必须是非空字符串列表")
    return tuple(str(item).strip() for item in value)


def _positive_map(value: object, label: str) -> dict[str, int]:
    raw = require_mapping(value, label)
    return {str(key): positive_int(item, f"{label}.{key}") for key, item in raw.items()}


def _paginate(values: Sequence, page: int, page_size: int) -> PageSlice:
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise SectFacilityError("页码必须是正整数", reason="页码无效")
    window = page_window(len(values), page, page_size)
    if page > window.page_count:
        raise SectFacilityError(
            f"页码超出范围:1至{window.page_count}",
            reason="页码超限",
            limit=window.page_count,
        )
    return PageSlice(
        window.current, window.page_count, values[window.start : window.stop]
    )


def _request_spec(
    identifier: str, grade: str, investments: Mapping[str, int] | None
) -> dict[str, object]:
    try:
        query = strict_text(identifier, "炼制编号或名称", error=SectFacilityError)
    except SectFacilityError as exc:
        raise SectFacilityError(str(exc), reason="缺少名称") from exc
    if not isinstance(grade, str):
        raise SectFacilityError("炼制品级必须是文本")
    actual = None
    if investments is not None:
        value = require_mapping(investments, "炼制投入", error=SectFacilityError)
        if set(value) - MATERIAL_CATEGORY_SET:
            raise SectFacilityError("炼制投入包含未知类别")
        actual = {
            key: nonnegative_int(amount, f"炼制投入.{key}", error=SectFacilityError)
            for key, amount in value.items()
        }
    return {"编号或名称": query, "品级": grade.strip(), "投入": actual}


def _activation_payload(value: ContributionTreasure | None) -> dict[str, object] | None:
    if value is None:
        return None
    return {
        "编号": value.treasure_id, "名称": value.name, "权柄": value.authority,
        "原贡献": value.contribution_before, "现贡献": value.contribution_after,
    }


def _payload_activation(value: object) -> ContributionTreasure | None:
    if value is None:
        return None
    raw = require_mapping(value, "宗门炼制.先天灵宝", error=SectFacilityError)
    identity = tuple(
        strict_text(raw.get(key), f"宗门炼制.先天灵宝.{key}", error=SectFacilityError)
        for key in ("编号", "名称", "权柄")
    )
    if "原贡献" in raw or "现贡献" in raw:
        return ContributionTreasure(
            *identity,
            contribution_before=nonnegative_int(raw.get("原贡献"), "原贡献", error=SectFacilityError),
            contribution_after=nonnegative_int(raw.get("现贡献"), "现贡献", error=SectFacilityError),
        )
    return ContributionTreasure(*identity, historical_summary=strict_text(
        raw.get("结果"), "宗门炼制.先天灵宝.结果", error=SectFacilityError,
    ))


def _result(payload: Mapping[str, object], replayed: bool) -> SectCraftResult:
    fields = {
        "设施",
        "请求",
        "宗门编号",
        "产出编号",
        "产出名称",
        "品级或器阶",
        "灵石消耗",
        "个人灵石余量",
        "贡献",
        "先天灵宝",
    }
    if set(payload) != fields:
        raise SectFacilityError("宗门炼制回执字段不完整")
    raw = require_mapping(payload["设施"], "炼制回执.设施", error=SectFacilityError)
    if (
        set(raw) != {"类型", "名称", "范围", "支持品级"}
        or raw["类型"] not in _FACILITY_TYPES
    ):
        raise SectFacilityError("宗门炼制设施回执无效")
    facility = SectFacility(
        raw["类型"],
        strict_text(raw["名称"], "设施名称", error=SectFacilityError),
        strict_text(raw["范围"], "设施范围", error=SectFacilityError),
        _require_texts(raw["支持品级"], "设施支持品级"),
    )
    strict_text(payload["宗门编号"], "回执宗门编号", error=SectFacilityError)
    product_id = strict_text(
        payload["产出编号"], "回执产出编号", error=SectFacilityError
    )
    name = strict_text(payload["产出名称"], "回执产出名称", error=SectFacilityError)
    if not isinstance(payload["品级或器阶"], str):
        raise SectFacilityError("回执品级或器阶必须是文本")
    activation = _payload_activation(payload["先天灵宝"])
    return SectCraftResult(
        facility,
        product_id,
        name,
        payload["品级或器阶"],
        nonnegative_int(payload["灵石消耗"], "回执灵石消耗", error=SectFacilityError),
        nonnegative_int(
            payload["个人灵石余量"], "回执灵石余量", error=SectFacilityError
        ),
        nonnegative_int(payload["贡献"], "回执贡献", error=SectFacilityError),
        activation,
        replayed,
    )


__all__ = ["SectFacilityService"]
