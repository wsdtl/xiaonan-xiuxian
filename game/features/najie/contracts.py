"""纳戒玩法的稳定只读结果。"""

from __future__ import annotations

from dataclasses import dataclass


class NajieQueryError(ValueError):
    """纳戒分类或页码查询无效。"""


class NajieStateError(RuntimeError):
    """玩家资产暂时无法形成合法纳戒视图。"""


@dataclass(frozen=True)
class NajieEntry:
    category: str
    content_id: str
    name: str
    grade_id: str
    grade_name: str
    quantity: int
    equipped_slots: tuple[str, ...]
    material_total: int | None
    instance_id: str = ""
    stage: str = ""
    level: int = 0


@dataclass(frozen=True)
class NajieSubcategorySummary:
    name: str
    entry_count: int
    total_quantity: int


@dataclass(frozen=True)
class NajieCategorySummary:
    name: str
    icon: str
    entry_count: int
    total_quantity: int
    subcategories: tuple[NajieSubcategorySummary, ...]


@dataclass(frozen=True)
class SpiritStoneGrade:
    grade_id: str
    grade_name: str
    quantity: int
    units: int


@dataclass(frozen=True)
class SpiritStoneView:
    total_units: int
    grades: tuple[SpiritStoneGrade, ...]


@dataclass(frozen=True)
class NajieHome:
    categories: tuple[NajieCategorySummary, ...]


@dataclass(frozen=True)
class NajieCategoryView:
    category: NajieCategorySummary


@dataclass(frozen=True)
class NajiePage:
    category: str
    subcategory: str
    icon: str
    page: int
    total_pages: int
    entry_count: int
    total_quantity: int
    start_index: int
    end_index: int
    entries: tuple[NajieEntry, ...]


@dataclass(frozen=True)
class NajieViewResult:
    """一次纳戒根命令的结果；分支与页码由玩法判定。"""

    kind: str
    home: NajieHome | None = None
    category: NajieCategoryView | None = None
    page: NajiePage | None = None


__all__ = [
    "NajieCategorySummary",
    "NajieCategoryView",
    "NajieEntry",
    "SpiritStoneGrade",
    "SpiritStoneView",
    "NajieHome",
    "NajiePage",
    "NajieQueryError",
    "NajieStateError",
    "NajieSubcategorySummary",
]
