"""升品玩法公共契约。"""

from __future__ import annotations

from dataclasses import dataclass

from plugins.xiuxian.game.core.promotion import MaterialPlan, UpgradeLine


class ShengpinError(ValueError):
    """升品失败原因与下层业务明细。"""

    def __init__(self, detail: str = "", *, reason: str = "", name: str = "") -> None:
        super().__init__(detail or reason)
        self.detail = detail
        self.reason = reason
        self.name = name


@dataclass(frozen=True)
class ShengpinResult:
    item_id: str
    item_name: str
    source_grade_id: str
    source_grade_name: str
    target_grade_id: str
    target_grade_name: str
    quantity: int
    unit_cost: int
    total_cost: int
    spirit_stone_before: int
    spirit_stone_after: int
    replayed: bool


@dataclass(frozen=True)
class CraftingPlan:
    kind: str
    name: str
    plan: MaterialPlan
    item_id: str
    quantity: int
    grade_id: str = ""


@dataclass(frozen=True)
class MaterialPlanView:
    category: str
    target_grade_id: str
    target_grade_name: str
    plan: MaterialPlan


__all__ = [
    "CraftingPlan",
    "MaterialPlanView",
    "ShengpinError",
    "ShengpinResult",
    "UpgradeLine",
]
