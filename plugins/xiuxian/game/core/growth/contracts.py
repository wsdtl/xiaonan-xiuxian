"""人物与道侣共用的修士成长计算契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from plugins.xiuxian.game.core.data import JsonDataError, require_mapping, strict_text


@dataclass(frozen=True)
class UnitResources:
    """人物与道侣共用的三资源快照：血气、神魂、精神及各自上限。"""

    health: float
    spirit: float
    soul: float
    health_max: float
    spirit_max: float
    soul_max: float

    def __post_init__(self) -> None:
        for field in (
            "health",
            "spirit",
            "soul",
            "health_max",
            "spirit_max",
            "soul_max",
        ):
            if float(getattr(self, field)) < 0:
                raise ValueError(f"单位资源不能为负:{field}")
        for field in ("health_max", "spirit_max", "soul_max"):
            if float(getattr(self, field)) <= 0:
                raise ValueError(f"单位资源上限必须为正:{field}")


class GrowthError(ValueError):
    """成长参数或正式规则无法完成计算。"""


@dataclass(frozen=True)
class GrowthStatus:
    initialized: bool
    realm_count: int
    maximum_level: int


@dataclass(frozen=True)
class RealmDefinition:
    realm_id: str
    name: str
    minimum_level: int
    maximum_level: int
    next_realm_id: str = ""
    #: 这一境界的自然寿数上限（年）。种族用 `寿元系数` 乘它：仙族活得久、诡异活得短。
    lifespan: int = 0


@dataclass(frozen=True)
class ExperienceAdvance:
    level_before: int
    level_after: int
    experience_before: int
    experience_after: int
    experience_gained: int
    levels_gained: int
    capped: bool


#: 基础属性的两种成长机制：`每级` 随等级长；`另计` 不进固定每级表（速度）。
PER_LEVEL = "每级"
SEPARATE = "另计"

#: 机制与百分比基数是同一件事的两半：吃成长值的必然逐级长，吃创建值的必然另计。
PERCENT_BASE_BY_MECHANISM: Mapping[str, str] = {
    PER_LEVEL: "成长值",
    SEPARATE: "基础数值",
}


def base_attribute_names(character_rule: Mapping[str, object]) -> tuple[str, ...]:
    """`人物.json.基础属性` 的键序：基础属性名单的唯一出处。

    数据里这里是 `{名称: 初始值}`，键序就是卡面、成长表与构筑契约的固定顺序。
    成长、战斗、敌人三处都从这里取名单，不再各写一份六项。
    """

    values = require_mapping(character_rule.get("基础属性"), "人物.基础属性")
    names = tuple(str(key) for key in values)
    if not names:
        raise JsonDataError("人物.基础属性不能为空")
    return names


@dataclass(frozen=True)
class BaseAttributeGrowthPlan:
    """每项基础属性挂的成长口径；名单与顺序只认 `人物.json`。"""

    names: tuple[str, ...]
    mechanisms: Mapping[str, str]
    percent_bases: Mapping[str, str]

    def growth_names(self) -> tuple[str, ...]:
        """`机制 = 每级` 的项：基础百分比乘成长值。

        成长值 = 升级 + 突破永久 + 血脉固定 + 功法固定；创建值不参与。
        """

        return tuple(
            name for name in self.names if self.mechanisms[name] == PER_LEVEL
        )

    def separate_names(self) -> tuple[str, ...]:
        """`机制 = 另计` 的项：不进固定每级表，百分比乘创建值（速度）。"""

        return tuple(
            name for name in self.names if self.mechanisms[name] == SEPARATE
        )


def resolve_base_attribute_growth(
    character_rule: Mapping[str, object],
    cultivation_rule: Mapping[str, object],
) -> BaseAttributeGrowthPlan:
    """把 `修士修炼.基础属性` 摊成每项基础属性的完整成长口径。

    `修士修炼.基础属性` 是按属性名挂的映射，只写**例外**：
    `{属性名: {"机制": …, "百分比基数": …}}`。名单与顺序都从
    `人物.json.基础属性` 的键派生，没有写到的项按 `每级` / `成长值` 走；写了
    `人物.json` 里没有的属性名直接拒绝——所以人物、修士修炼、构筑契约三处不可能
    再各写一份名单。
    """

    names = base_attribute_names(character_rule)
    declared = require_mapping(
        cultivation_rule.get("基础属性"), "修士修炼.基础属性"
    )
    unknown = sorted(set(str(key) for key in declared) - set(names))
    if unknown:
        raise JsonDataError(
            "修士修炼.基础属性含人物.json没有的属性:" + ",".join(unknown)
        )
    mechanisms: dict[str, str] = {}
    percent_bases: dict[str, str] = {}
    for name in names:
        raw = declared.get(name)
        entry: Mapping[str, object] = (
            {} if raw is None else require_mapping(raw, f"修士修炼.基础属性.{name}")
        )
        mechanism = strict_text(
            entry.get("机制") or PER_LEVEL, f"修士修炼.基础属性.{name}.机制"
        )
        expected = PERCENT_BASE_BY_MECHANISM.get(mechanism)
        if expected is None:
            raise JsonDataError(
                f"基础属性 {name} 的机制不合法:{mechanism};"
                f"可选 {','.join(PERCENT_BASE_BY_MECHANISM)}"
            )
        percent_base = strict_text(
            entry.get("百分比基数") or expected,
            f"修士修炼.基础属性.{name}.百分比基数",
        )
        if percent_base != expected:
            raise JsonDataError(
                f"基础属性 {name} 是{mechanism}成长,"
                f"百分比基数必须是{expected},当前 {percent_base}"
            )
        mechanisms[name] = mechanism
        percent_bases[name] = percent_base
    plan = BaseAttributeGrowthPlan(names, mechanisms, percent_bases)
    if not plan.growth_names():
        raise JsonDataError("修士修炼.基础属性缺少每级成长项")
    return plan


__all__ = [
    "BaseAttributeGrowthPlan",
    "ExperienceAdvance",
    "GrowthError",
    "GrowthStatus",
    "PERCENT_BASE_BY_MECHANISM",
    "PER_LEVEL",
    "RealmDefinition",
    "SEPARATE",
    "base_attribute_names",
    "resolve_base_attribute_growth",
]
