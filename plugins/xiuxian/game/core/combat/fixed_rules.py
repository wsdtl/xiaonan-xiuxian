"""固定战斗规则：不是事件监听，不建效果窗口。

器律需要“对男性增伤”“目标优先血气最低”“伤害无视护盾”这类固定规则。
它们只在伤害/选目标时读取，不产生事件，也不进响应链。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class TargetCondition:
    """目标条件；字段为空表示不限制。"""

    gender: str = ""
    has_shield: bool | None = None
    status: str = ""
    status_category: str = ""
    health_ratio_at_most: float | None = None
    health_ratio_at_least: float | None = None
    level_above_source: bool = False

    def matches(self, source, target) -> bool:
        if self.gender and str(getattr(target, "gender", "")) != self.gender:
            return False
        shield = float(getattr(target, "shield", 0.0))
        if self.has_shield is True and shield <= 0:
            return False
        if self.has_shield is False and shield > 0:
            return False
        if self.status:
            names = {str(getattr(status, "name", "")) for status in target.statuses}
            if self.status not in names:
                return False
        if self.status_category:
            categories = {
                str(getattr(status, "category", "")) for status in target.statuses
            }
            if self.status_category not in categories:
                return False
        health = float(getattr(target, "health", 0.0))
        maximum = max(1.0, float(getattr(target, "attributes", {}).get("血气上限", 1.0)))
        ratio = health / maximum
        if self.health_ratio_at_most is not None and ratio > self.health_ratio_at_most:
            return False
        if self.health_ratio_at_least is not None and ratio < self.health_ratio_at_least:
            return False
        if self.level_above_source and int(getattr(target, "level", 1)) <= int(
            getattr(source, "level", 1)
        ):
            return False
        return True


@dataclass(frozen=True)
class FixedDamageRule:
    condition: TargetCondition
    multiplier: float

    @classmethod
    def from_definition(cls, raw: Mapping[str, object]) -> FixedDamageRule:
        maximum = float(raw.get("目标血气至多", 0) or 0)
        minimum = float(raw.get("目标血气至少", 0) or 0)
        shield = raw.get("目标有护盾")
        return cls(
            TargetCondition(
                gender=str(raw.get("目标性别") or ""),
                has_shield=True if shield == "是" else False if shield == "否" else None,
                status=str(raw.get("目标状态") or ""),
                status_category=str(raw.get("目标状态类别") or ""),
                health_ratio_at_most=maximum if maximum > 0 else None,
                health_ratio_at_least=minimum if minimum > 0 else None,
                level_above_source=raw.get("目标等级高于来源") == "是",
            ),
            float(raw.get("倍率", 1.0)),
        )

    def apply(self, source, target, damage: float) -> float:
        if not self.condition.matches(source, target):
            return damage
        return damage * float(self.multiplier)


@dataclass(frozen=True)
class TargetPriority:
    field: str
    descending: bool = False

    def key(self, target) -> float:
        attributes = getattr(target, "attributes", {})
        if self.field == "血气比例":
            maximum = max(1.0, float(attributes.get("血气上限", 1.0)))
            return float(getattr(target, "health", 0.0)) / maximum
        if self.field == "护盾":
            return float(getattr(target, "shield", 0.0))
        return float(attributes.get(self.field, 0.0))
