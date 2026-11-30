"""宗门藏经阁的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass

from plugins.xiuxian.game.core.database import DatabaseMutation
from plugins.xiuxian.game.core.sect import SectMember


class SectLibraryError(RuntimeError):
    """藏经阁无法完成当前查询或借阅。"""


class SectLibraryConflictError(SectLibraryError):
    """借阅期间人物或宗门状态已经变化。"""

    def __init__(self, detail: str, *, request_conflict: bool = False) -> None:
        super().__init__(detail)
        self.request_conflict = request_conflict


class SectLibraryMembershipError(SectLibraryError):
    """当前人物尚未加入宗门。"""


@dataclass(frozen=True)
class SectLibraryStatus:
    initialized: bool


@dataclass(frozen=True)
class SectTechnique:
    content_id: str
    name: str
    grade_id: str
    grade_name: str


class SectTechniqueLookupError(SectLibraryError):
    """本宗功法查询未得到唯一条目。"""

    def __init__(self, query: str, matches: tuple[SectTechnique, ...]) -> None:
        super().__init__("藏经阁中没有找到唯一功法")
        self.query = query
        self.matches = matches


@dataclass(frozen=True)
class SectBorrowPlan:
    member: SectMember
    technique: SectTechnique
    guards: tuple[DatabaseMutation, ...]


@dataclass(frozen=True)
class SectLibraryView:
    sect_id: str
    techniques: tuple[SectTechnique, ...]


@dataclass(frozen=True)
class SectBorrowResult:
    slot: int
    technique: SectTechnique
    replayed: bool


__all__ = [
    "SectBorrowPlan",
    "SectBorrowResult",
    "SectLibraryConflictError",
    "SectLibraryError",
    "SectLibraryStatus",
    "SectLibraryView",
    "SectTechnique",
    "SectTechniqueLookupError",
]
