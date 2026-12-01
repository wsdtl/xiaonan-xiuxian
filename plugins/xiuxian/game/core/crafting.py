"""炼制环境、材料节省与个人灵石消耗的共用规则。"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    nonempty_text,
    nonnegative_int,
    positive_int,
    require_mapping,
    sequence,
    strict_text,
)
from plugins.xiuxian.game.core.location import LocationService, PlayerLocation
from plugins.xiuxian.game.core.database import LocationMutation
from plugins.xiuxian.game.core.world import CRAFT_KINDS, CraftFacility, LocationQuery, WorldService

if TYPE_CHECKING:
    from plugins.xiuxian.game.core.asset import AssetEntry, AssetService

_MATERIAL_SAVING_SCALE = 10_000
_CRAFT_KINDS = frozenset(CRAFT_KINDS)


def facility_payload(facility: CraftFacility | None) -> dict[str, object] | None:
    if facility is None:
        return None
    return {
        "类别": facility.category,
        "名称": facility.name,
        "材料节省万分比": facility.material_saving_bp,
    }


def facility_from_payload(
    value: object, label: str = "事务.设施"
) -> CraftFacility | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError(f"{label }必须是对象")
    category = str(value.get("类别") or "").strip()
    name = str(value.get("名称") or "").strip()
    raw_saving = value.get("材料节省万分比", 0)
    if category not in _CRAFT_KINDS or not name:
        raise ValueError(f"{label }缺少类别或名称")
    if (
        isinstance(raw_saving, bool)
        or not isinstance(raw_saving, int)
        or not 0 <= raw_saving <= _MATERIAL_SAVING_SCALE
    ):
        raise ValueError(f"{label }.材料节省万分比不合法")
    return CraftFacility(category, name, raw_saving)


def material_quantity(required: int, saving_bp: int) -> int:
    """按总需求一次性结算材料节省；批量越大，越容易把小数凑成整数。"""

    if isinstance(required, bool) or not isinstance(required, int) or required < 0:
        raise ValueError("材料需求必须是非负整数")
    if (
        isinstance(saving_bp, bool)
        or not isinstance(saving_bp, int)
        or not 0 <= saving_bp <= _MATERIAL_SAVING_SCALE
    ):
        raise ValueError("材料节省必须在 0 到 10000 的整数万分比之间")
    return max(1, required - required * saving_bp // _MATERIAL_SAVING_SCALE)


@dataclass(frozen=True)
class CraftEnvironment:
    location_name: str
    location: PlayerLocation
    facility: CraftFacility | None = None

    @property
    def location_guard(self) -> LocationMutation:
        current = self.location
        return LocationMutation(
            current.game_user_id, current.xy, current.version, current.space_type,
            current.space_id, check_only=True,
        )

    @property
    def facility_name(self) -> str:
        return self.facility.name if self.facility else "随身"


async def current_environment(
    location: LocationService,
    world: WorldService,
    game_user_id: str,
    category: str,
) -> CraftEnvironment:
    """各空间均可随身炼制；只有地表同类城池设施提供节材。"""

    if category not in _CRAFT_KINDS:
        raise ValueError(f"未知炼制类别:{category }")
    current = await location.current(game_user_id)
    if current.space_type != "地表":
        return CraftEnvironment("随身", current)
    place = world.locate(LocationQuery(xy=current.xy))
    facility = place.facility
    if facility is not None and facility.category != category:
        facility = None
    return CraftEnvironment(place.location_name or "随身", current, facility)


@dataclass(frozen=True)
class CraftCostPlan:
    """一次炼制的灵石计划：单价、数量、总价、是否足够。"""

    kind: str
    grade_or_stage: str
    unit_cost: int
    quantity: int
    total_cost: int
    stones: int
    affordable: bool


def plan_craft_cost(
    rules: "CraftCostRules | None",
    kind: str,
    grade_or_stage: str,
    quantity: int,
    stones: int,
) -> CraftCostPlan:
    """炼丹/炼器共用的成本计划；只做计划，不扣灵石。"""

    count = max(1, int(quantity))
    unit = rules.cost(kind, grade_or_stage) if rules is not None else 0
    total = unit * count
    balance = max(0, int(stones))
    return CraftCostPlan(
        kind, str(grade_or_stage), unit, count, total, balance, balance >= total
    )


class CraftCostRules:
    """普通炼制与宗门炼制共用的灵石消耗表。"""

    def __init__(self, data: JsonDataService) -> None:
        raw = require_mapping(data.dataset("灵石消耗").get("灵石消耗"), "灵石消耗")
        base = require_mapping(raw.get("基础"), "灵石消耗.基础")
        self._base = {
            kind: positive_int(base.get(kind), f"灵石消耗.基础.{kind }")
            for kind in _CRAFT_KINDS
        }
        self._stage_multiplier = {
            str(key): positive_int(value, f"灵石消耗.器阶倍率.{key }")
            for key, value in require_mapping(
                raw.get("器阶倍率"), "灵石消耗.器阶倍率"
            ).items()
        }
        grade_rows = data.dataset("基础定义").get("品级")
        if not isinstance(grade_rows, Sequence) or isinstance(grade_rows, (str, bytes)):
            raise JsonDataError("品级.json 必须是数组")
        self._grade_multiplier: dict[str, int] = {}
        for index, row in enumerate(grade_rows):
            item = require_mapping(row, f"品级[{index }]")
            name = str(item.get("名称") or "").strip()
            if not name or name in self._grade_multiplier:
                raise JsonDataError(f"品级名称重复或为空:{name }")
            self._grade_multiplier[name] = positive_int(
                item.get("宗门炼制倍率"), f"品级[{index }].宗门炼制倍率"
            )

    def cost(self, kind: str, grade_or_stage: str) -> int:
        if kind not in _CRAFT_KINDS:
            raise ValueError(f"未知炼制类别:{kind }")
        key = str(grade_or_stage or "").strip()
        multiplier = (
            self._stage_multiplier.get(key)
            if kind == "炼器"
            else self._grade_multiplier.get(key)
        )
        if multiplier is None:
            raise ValueError(f"灵石消耗缺少{kind }的{key }倍率")
        return self._base[kind] * multiplier


# --- 三个炼制服务共用的载荷校验、数据集查名与材料条目 -------------------

def payload_text(value: object, label: str) -> str:
    """严格文本；载荷校验统一抛 ValueError，由各服务包成自己的冲突错误。"""

    return strict_text(value, label, error=ValueError)


def payload_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=ValueError)


def payload_nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=ValueError)


def require_texts(value: object, label: str) -> tuple[str, ...]:
    return tuple(strict_text(raw, label) for raw in sequence(value, label))


def request_text(value: object, label: str, *, error: type[Exception]) -> str:
    """非空文本；域错误类型由调用方传入，保证命令层捕获的异常不变。"""

    return nonempty_text(value, label, error=error)


def item_ids(data: JsonDataService, category: str) -> set[str]:
    return {
        item_id
        for item_id in data.entities("基础物品")
        if data.entity_record("基础物品", item_id).number_category == category
    }


def entity_name(data: JsonDataService, item_id: str) -> str:
    return strict_text(
        data.entity("基础物品", item_id).get("名称"), f"物品 {item_id }.名称"
    )


async def material_entries(
    asset: AssetService,
    game_user_id: str,
    *,
    categories: Collection[str],
) -> tuple[AssetEntry, ...]:
    snapshot = await asset.snapshot(game_user_id)
    return tuple(
        entry
        for entry in snapshot.entries
        if entry.category == "基础物品" and entry.subcategory in categories
    )


@dataclass(frozen=True)
class MaterialTake:
    """一次材料分配：从某个库存条目取走的数量。"""

    entry: AssetEntry
    quantity: int


def material_candidates(
    asset: AssetService,
    entries: Sequence[AssetEntry],
    *,
    category: str,
    item_id: str,
    minimum_grade: Any = None,
) -> tuple[AssetEntry, ...]:
    """按品级、编号、实例键排序的材料候选。

    只做筛选和排序；是否够用、够多少由 take_materials 决定。炼丹与炼器
    共用同一口径，避免两处分别写排序键和最低品级判断。
    """

    return tuple(
        sorted(
            (
                entry
                for entry in entries
                if entry.subcategory == category
                and (not item_id or entry.content_id == item_id)
                and (
                    minimum_grade is None
                    or asset.grade(entry.grade_id).order >= minimum_grade.order
                )
            ),
            key=lambda entry: (
                asset.grade(entry.grade_id).order,
                entry.content_id,
                entry.instance_key,
            ),
        )
    )


def take_materials(
    candidates: Sequence[AssetEntry],
    need: int,
    *,
    remaining: dict[int, int] | None = None,
) -> tuple[tuple[MaterialTake, ...], int]:
    """从候选条目中按顺序取料，返回分配明细与仍未满足的数量。

    remaining 为空时直接读 entry.quantity；炼丹传入 remaining 防止同一
    条目被多个材料需求重复消费。
    """

    takes: list[MaterialTake] = []
    pending = max(0, int(need))
    for entry in candidates:
        if pending <= 0:
            break
        available = (
            entry.quantity
            if remaining is None
            else remaining.get(id(entry), 0)
        )
        take = min(pending, available)
        if take <= 0:
            continue
        if remaining is not None:
            remaining[id(entry)] = available - take
        takes.append(MaterialTake(entry, take))
        pending -= take
    return tuple(takes), pending
