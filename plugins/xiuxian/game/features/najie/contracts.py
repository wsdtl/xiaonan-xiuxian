"""纳戒玩法的稳定只读结果。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class NajieQueryError(ValueError):
    """纳戒查询未通过，附带可供回复使用的分类或页码事实。"""

    def __init__(
        self,
        kind: Literal["格式", "未知分类", "未知大类", "未知分项", "页码无效", "页码超界"],
        *,
        query: str = "",
        category: str = "",
        candidates: tuple[str, ...] = (),
        page: int = 0,
        total_pages: int = 0,
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.query = query
        self.category = category
        self.candidates = candidates
        self.page = page
        self.total_pages = total_pages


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


NajieKind = Literal["home", "page"]


@dataclass(frozen=True)
class NajieViewResult:
    """一次纳戒根命令的结果；分支与页码由玩法判定。"""

    kind: NajieKind
    home: NajieHome | None = None
    page: NajiePage | None = None


__all__ = [
    "NajieCategorySummary",
    "NajieEntry",
    "SpiritStoneGrade",
    "SpiritStoneView",
    "NajieHome",
    "NajiePage",
    "NajieQueryError",
    "NajieStateError",
    "NajieSubcategorySummary",
]
