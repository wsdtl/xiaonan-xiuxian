"""解释本宗芥子空间建筑规则，并原子完成产出。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import wraps
from typing import Any, TypeVar

from game.core.alchemy import AlchemyService
from game.core.asset import (
    AssetEntry,
    AssetService,
    AssetStateError,
    InventoryAdjustment,
)
from game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    positive_int,
    nonempty_text,
)
from game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    SharedConstraintError,
    StateConflictError,
    TransactionCommand,
)
from game.core.forging import ForgingService
from game.core.formation import FormationService
from game.core.location import LocationService
from game.core.sect import SectMember, SectService
from game.core.sect_assets import (
    SectAssetError,
    SectAssetService,
    SectProductGain,
)
from game.core.sect_progress import SectProgressService

from .contracts import (
    SectAlchemyPreview,
    SectCraftResult,
    SectFacility,
    SectFacilityEntry,
    SectFacilityError,
    SectFacilityPage,
    SectFacilityStatus,
    SectForgingPreview,
    SectFormationPreview,
)

_FACILITY_TYPES = ("炼器", "炼丹", "炼阵")

_T = TypeVar("_T")


def _translate_asset_errors(method: Any) -> Any:
    @wraps(method)
    async def wrapped(*args: object, **kwargs: object) -> _T:
        try:
            return await method(*args, **kwargs)
        except (SectAssetError, AssetStateError) as exc:
            raise SectFacilityError(str(exc)) from exc

    return wrapped


class SectFacilityService:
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
    ) -> None:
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
        self._initialized = False
        self._facilities: dict[str, SectFacility] = {}
        self._base_cost: dict[str, int] = {}
        self._grade_multiplier: dict[str, int] = {}
        self._stage_multiplier: dict[str, int] = {}

    def initialize(self) -> SectFacilityStatus:
        if self._initialized:
            raise RuntimeError("炼制核心已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于炼制核心启动")
        building_sources = {
            "炼器": ("百炼堂规则", "百炼堂"),
            "炼丹": ("丹鼎阁规则", "丹鼎阁"),
            "炼阵": ("演阵台规则", "演阵台"),
        }
        for facility_type in _FACILITY_TYPES:
            dataset, key = building_sources[facility_type]
            value = require_mapping(
                self._data.dataset(dataset).get(key),
                f"炼制.建筑.{facility_type }",
            )
            supported = _require_texts(
                value.get("支持品级"), f"炼制.建筑.{facility_type }.支持品级"
            )
            self._facilities[facility_type] = SectFacility(
                facility_type,
                nonempty_text(value.get("名称"), f"炼制.建筑.{facility_type }.名称"),
                nonempty_text(value.get("范围"), f"炼制.建筑.{facility_type }.范围"),
                supported,
            )
        costs = self._data.dataset("灵石消耗").get("灵石消耗")
        base = require_mapping(costs.get("基础"), "炼制.灵石消耗.基础")
        self._base_cost = {
            kind: positive_int(base.get(kind), f"炼制.灵石消耗.基础.{kind }")
            for kind in _FACILITY_TYPES
        }
        grade_rows = self._data.dataset("基础定义").get("品级")
        if not isinstance(grade_rows, Sequence) or isinstance(grade_rows, (str, bytes)):
            raise JsonDataError("品级.json 必须是数组")
        self._grade_multiplier = {}
        for index, raw in enumerate(grade_rows):
            row = require_mapping(raw, f"品级[{index }]")
            name = nonempty_text(row.get("名称"), f"品级[{index }].名称")
            if name in self._grade_multiplier:
                raise JsonDataError(f"品级名称重复：{name }")
            self._grade_multiplier[name] = positive_int(
                row.get("宗门炼制倍率"), f"品级[{index }].宗门炼制倍率"
            )
        self._stage_multiplier = _positive_map(
            costs.get("器阶倍率"), "炼制.灵石消耗.器阶倍率"
        )
        settlement = require_mapping(
            self._data.dataset("结算").get("结算"), "炼制.结算"
        )
        if settlement.get("失败") != "不扣灵石、不扣材料、不产出":
            raise JsonDataError("炼制失败必须不扣灵石、不扣材料、不产出")
        self._initialized = True
        return self.status()

    def status(self) -> SectFacilityStatus:
        return SectFacilityStatus(self._initialized, tuple(self._facilities.values()))

    def facility(self, facility_type: str) -> SectFacility:
        self._require()
        try:
            return self._facilities[str(facility_type).strip()]
        except KeyError as exc:
            raise SectFacilityError("未知炼制") from exc

    def cost(self, facility_type: str, grade_or_stage: str) -> int:
        self._require()
        facility = self.facility(facility_type)
        key = str(grade_or_stage or "").strip()
        if key not in facility.supported_grades:
            raise SectFacilityError("该建筑不支持此品级或器阶")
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
        member, entries, stones = await self._context(game_user_id)
        facility = self.facility("炼器")
        if not stage:
            values = tuple(
                SectFacilityEntry(
                    name,
                    name,
                    f"{len (self ._forging .laws (name ))}道器律",
                    True,
                )
                for name in ("灵器", "法器", "法宝", "后天灵宝")
            )
            return SectFacilityPage(facility, member.role, stones, "总览", values)
        laws = self._forging.laws(stage)
        current, total, selected = _paginate(laws, page, 20)
        values = tuple(
            SectFacilityEntry(
                law.law_id,
                law.name,
                f"材料{len (law .materials )}项",
                self._forging.assess(law.law_id, entries).can_forge,
            )
            for law in selected
        )
        return SectFacilityPage(
            facility, member.role, stones, stage, values, current, total
        )

    async def alchemy_page(
        self, game_user_id: str, category: str = "", page: int = 1
    ) -> SectFacilityPage:
        member, entries, stones = await self._context(game_user_id)
        facility = self.facility("炼丹")
        if not category:
            values = tuple(
                SectFacilityEntry(
                    name,
                    name,
                    f"{len (self ._alchemy .recipes (name ))}种丹药",
                    True,
                )
                for name in ("恢复丹", "战丹", "突破丹", "特殊丹")
            )
            return SectFacilityPage(facility, member.role, stones, "总览", values)
        recipes = self._alchemy.recipes(category)
        current, total, selected = _paginate(recipes, page, 20)
        values = tuple(
            SectFacilityEntry(
                recipe.recipe_id,
                recipe.medicine_name,
                f"材料{len (recipe .materials )}项",
                self._alchemy.assess(recipe.recipe_id, entries).can_refine,
            )
            for recipe in selected
        )
        return SectFacilityPage(
            facility, member.role, stones, category, values, current, total
        )

    async def formation_page(
        self, game_user_id: str, page: int = 1
    ) -> SectFacilityPage:
        member, _, stones = await self._context(game_user_id)
        facility = self.facility("炼阵")
        current, total, selected = _paginate(self._formation.formations(), page, 20)
        values = tuple(
            SectFacilityEntry(
                formation.formation_id,
                formation.name,
                formation.core,
                True,
            )
            for formation in selected
        )
        return SectFacilityPage(
            facility, member.role, stones, "阵法", values, current, total
        )

    async def preview_forging(
        self, game_user_id: str, identifier: str
    ) -> SectForgingPreview:
        member, entries, stones = await self._context(game_user_id)
        assessment = self._forging.assess(identifier, entries)
        cost = self.cost("炼器", assessment.law.stage)
        cost = await self._discounted_cost(member.sect_id, cost)
        return SectForgingPreview(
            self.facility("炼器"), member.role, stones, cost, assessment
        )

    async def preview_alchemy(
        self, game_user_id: str, identifier: str, grade: str = "黄品"
    ) -> SectAlchemyPreview:
        member, entries, stones = await self._context(game_user_id)
        assessment = self._alchemy.assess(identifier, entries, grade)
        cost = self.cost("炼丹", assessment.medicine_grade_name)
        cost = await self._discounted_cost(member.sect_id, cost)
        return SectAlchemyPreview(
            self.facility("炼丹"), member.role, stones, cost, assessment
        )

    async def preview_formation(
        self,
        game_user_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
    ) -> SectFormationPreview:
        member, entries, stones = await self._context(game_user_id)
        assessment = self._formation.assess(identifier, grade, entries, investments)
        grade_key = str(assessment.grade_name)
        if not grade_key.endswith("品"):
            grade_key = f"{grade_key }品"
        cost = self.cost("炼阵", grade_key)
        if grade_key == "圣品":
            cost += sum(item.required for item in assessment.requirements) * 1_000
        cost = await self._discounted_cost(member.sect_id, cost)
        return SectFormationPreview(
            self.facility("炼阵"), member.role, stones, cost, assessment
        )

    async def _discounted_cost(self, sect_id: str, cost: int) -> int:
        if self._progress is None:
            return cost
        snapshot = await self._progress.snapshot(sect_id)
        return max(1, int(cost * snapshot.facility_cost_multiplier))

    @_translate_asset_errors
    async def forge(
        self, game_user_id: str, request_id: str, identifier: str
    ) -> SectCraftResult:
        member = await self._member_in_cave(game_user_id)
        replay = await self._replay(game_user_id, request_id, "宗门炼器", identifier)
        if replay is not None:
            return replay
        preview = await self.preview_forging(game_user_id, identifier)
        if not preview.assessment.can_forge:
            raise SectFacilityError("兽宝和灵矿不足以炼成该器律")
        materials = (
            preview.assessment.beast_materials + preview.assessment.mineral_materials
        )
        inventory = await self._asset.plan_inventory_changes(
            game_user_id,
            tuple(
                InventoryAdjustment(item.item_id, item.grade_id, -item.quantity)
                for item in materials
            ),
        )
        plan = await self._sect_assets.plan_craft(
            game_user_id,
            member.sect_id,
            preview.spirit_stone_cost,
            materials,
            SectProductGain("器律", preview.assessment.law.law_id),
        )
        payload = _payload(
            preview.facility,
            identifier,
            preview.assessment.law.name,
            preview.assessment.law.stage,
            preview.spirit_stone_cost,
            plan.spirit_stones_after,
            plan.contribution,
        )
        replayed = await self._commit(
            game_user_id,
            request_id,
            "宗门炼器",
            (*inventory.operations, *plan.operations),
            payload,
        )
        return _result(preview.facility, payload, replayed, plan.treasure_activation)

    @_translate_asset_errors
    async def refine(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade: str = "黄品",
    ) -> SectCraftResult:
        member = await self._member_in_cave(game_user_id)
        replay = await self._replay(game_user_id, request_id, "宗门炼丹", identifier)
        if replay is not None:
            return replay
        preview = await self.preview_alchemy(game_user_id, identifier, grade)
        assessment = preview.assessment
        if not assessment.can_refine:
            raise SectFacilityError("材料不足以炼成该丹药")
        materials = assessment.materials
        inventory = await self._asset.plan_inventory_changes(
            game_user_id,
            tuple(
                InventoryAdjustment(item.item_id, item.grade_id, -item.quantity)
                for item in materials
            ),
        )
        plan = await self._sect_assets.plan_craft(
            game_user_id,
            member.sect_id,
            preview.spirit_stone_cost,
            materials,
            SectProductGain(
                "丹药",
                assessment.recipe.medicine_id,
                assessment.medicine_grade_id,
            ),
        )
        payload = _payload(
            preview.facility,
            identifier,
            assessment.recipe.medicine_name,
            assessment.medicine_grade_name,
            preview.spirit_stone_cost,
            plan.spirit_stones_after,
            plan.contribution,
        )
        replayed = await self._commit(
            game_user_id,
            request_id,
            "宗门炼丹",
            (*inventory.operations, *plan.operations),
            payload,
        )
        return _result(preview.facility, payload, replayed, plan.treasure_activation)

    @_translate_asset_errors
    async def form(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade: str,
        investments: Mapping[str, int] | None = None,
    ) -> SectCraftResult:
        member = await self._member_in_cave(game_user_id)
        request_key = f"{identifier }:{grade }"
        replay = await self._replay(game_user_id, request_id, "宗门炼阵", request_key)
        if replay is not None:
            return replay
        preview = await self.preview_formation(
            game_user_id, identifier, grade, investments
        )
        assessment = preview.assessment
        if not assessment.can_form:
            raise SectFacilityError("兽宝、灵矿和灵植不足以炼成该阵法")
        actual = tuple(
            (item.category, item.required) for item in assessment.requirements
        )
        inventory = await self._asset.plan_inventory_changes(
            game_user_id,
            tuple(
                InventoryAdjustment(item.item_id, item.grade_id, -item.quantity)
                for item in assessment.materials
            ),
        )
        plan = await self._sect_assets.plan_craft(
            game_user_id,
            member.sect_id,
            preview.spirit_stone_cost,
            assessment.materials,
            SectProductGain(
                "阵法",
                assessment.formation.formation_id,
                assessment.grade_id,
                materials=actual if assessment.grade_id == "05" else (),
                instance_key=request_id if assessment.grade_id == "05" else "",
            ),
        )
        payload = _payload(
            preview.facility,
            request_key,
            assessment.formation.name,
            str(assessment.grade_name),
            preview.spirit_stone_cost,
            plan.spirit_stones_after,
            plan.contribution,
        )
        replayed = await self._commit(
            game_user_id,
            request_id,
            "宗门炼阵",
            (*inventory.operations, *plan.operations),
            payload,
        )
        return _result(preview.facility, payload, replayed, plan.treasure_activation)

    async def _context(
        self, game_user_id: str
    ) -> tuple[SectMember, tuple[AssetEntry, ...], int]:
        member = await self._member_in_cave(game_user_id)
        snapshot = await self._asset.snapshot(game_user_id)
        entries = tuple(
            item
            for item in snapshot.entries
            if item.category == "基础物品"
            and item.subcategory in {"兽宝", "灵植", "灵矿"}
        )
        return member, entries, await self._asset.spirit_stone_balance(game_user_id)

    async def _member_in_cave(self, game_user_id: str) -> SectMember:
        self._require_runtime()
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise SectFacilityError("尚未加入宗门")
        sect = await self._sect.sect(member.sect_id)
        current = await self._location.current(game_user_id)
        if (
            sect is None
            or current.space_type != "芥子空间"
            or current.space_id != sect.space_id
        ):
            raise SectFacilityError("只有在本宗园区才能使用炼制")
        return member

    async def _replay(
        self,
        game_user_id: str,
        request_id: str,
        business_type: str,
        request_key: str,
    ) -> SectCraftResult | None:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is None:
            return None
        payload = committed.payload
        if (
            committed.receipt.business_type != business_type
            or payload.get("请求") != request_key
        ):
            raise SectFacilityError("请求编号已经用于其他操作")
        return _result(
            self.facility(str(payload.get("设施类型") or "")),
            payload,
            True,
            None,
        )

    async def _commit(
        self,
        game_user_id: str,
        request_id: str,
        business_type: str,
        operations: Sequence[object],
        payload: dict[str, object],
    ) -> bool:
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    str(request_id or "").strip(),
                    business_type,
                    tuple(operations),
                    payload,
                )
            )
        except IdempotencyConflictError as exc:
            raise SectFacilityError("请求编号已经用于其他操作") from exc
        except (StateConflictError, SharedConstraintError) as exc:
            raise SectFacilityError("宗门或个人资产刚刚发生变化，请重新审材") from exc
        except (SectAssetError, AssetStateError) as exc:
            raise SectFacilityError(str(exc)) from exc
        return receipt.replayed

    def _require_runtime(self) -> None:
        self._require()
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
            )
        ):
            raise RuntimeError("炼制核心没有装配生产依赖")

    def _require(self) -> None:
        if not self._initialized:
            raise RuntimeError("炼制核心尚未初始化")


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or not value
        or any(not str(item).strip() for item in value)
    ):
        raise JsonDataError(f"{label }必须是非空字符串列表")
    return tuple(str(item).strip() for item in value)


def _positive_map(value: object, label: str) -> dict[str, int]:
    raw = require_mapping(value, label)
    return {
        str(key): positive_int(item, f"{label }.{key }") for key, item in raw.items()
    }


def _paginate(values: Sequence, page: int, page_size: int) -> tuple[int, int, Sequence]:
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise SectFacilityError("页码必须是正整数")
    page_count = max(1, (len(values) + page_size - 1) // page_size)
    if page > page_count:
        raise SectFacilityError(f"页码超出范围：1至{page_count }")
    start = (page - 1) * page_size
    return page, page_count, values[start : start + page_size]


def _payload(
    facility: SectFacility,
    request_key: str,
    product_name: str,
    grade_or_stage: str,
    cost: int,
    stones_after: int,
    contribution: int,
) -> dict[str, object]:
    return {
        "设施类型": facility.facility_type,
        "设施名称": facility.name,
        "请求": request_key,
        "产出编号": request_key,
        "产出名称": product_name,
        "品级或器阶": grade_or_stage,
        "灵石消耗": cost,
        "个人灵石余量": stones_after,
        "贡献": contribution,
    }


def _result(
    facility: SectFacility,
    payload: Mapping[str, object],
    replayed: bool,
    activation: object | None,
) -> SectCraftResult:
    return SectCraftResult(
        facility,
        str(payload.get("产出编号") or ""),
        str(payload.get("产出名称") or ""),
        str(payload.get("品级或器阶") or ""),
        int(payload.get("灵石消耗") or 0),
        int(payload.get("个人灵石余量") or 0),
        int(payload.get("贡献") or 0),
        activation,
        replayed,
    )


__all__ = ["SectFacilityService"]
