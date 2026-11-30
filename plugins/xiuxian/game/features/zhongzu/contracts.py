"""种族图鉴的公共结果。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RaceEntry:
    """一个种族：编号是稳定标识，其余是登记表里的事实。"""

    number: str
    name: str
    lifespan: float


@dataclass(frozen=True)
class RacePage:
    """一页按正式编号排序的种族。"""
    races: tuple[RaceEntry, ...]


@dataclass(frozen=True)
class RaceOverview:
    """种族图鉴：总数与按编号划分的页面。"""

    total: int
    pages: tuple[RacePage, ...]


__all__ = ["RaceEntry", "RacePage", "RaceOverview"]
