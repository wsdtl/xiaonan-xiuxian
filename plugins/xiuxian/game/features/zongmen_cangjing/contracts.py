"""宗门藏经阁玩法的稳定结果。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.sect_library import SectBorrowResult, SectTechnique


class CangjingFeatureError(RuntimeError):
    """当前玩家无法完成藏经阁操作。"""

    def __init__(
        self,
        detail: str = "",
        *,
        kind: Literal[
            "", "分支格式", "借阅格式", "页码无效", "槽位无效", "无可用槽位",
            "功法查询", "未入宗门", "园区限制", "状态限制", "状态变化", "请求冲突",
            "槽位超限", "功法重复",
        ] = "",
        query: str = "",
        candidates: tuple[SectTechnique, ...] = (),
    ) -> None:
        super().__init__(detail or kind)
        self.kind = kind
        self.query = query
        self.candidates = candidates


@dataclass(frozen=True)
class CangjingAction:
    action_id: str
    condition: str
    command: str
    behavior: str
    style: str


@dataclass(frozen=True)
class CangjingPage:
    page: int
    page_count: int
    total_entries: int
    entries: tuple[SectTechnique, ...]


@dataclass(frozen=True)
class CangjingEntry:
    """一次藏经阁根命令的结果；分支与参数合规由玩法判定。"""

    page: CangjingPage | None = None
    technique: SectTechnique | None = None
    slots: int = 0
    borrowed: SectBorrowResult | None = None


__all__ = [
    "CangjingAction",
    "CangjingEntry",
    "CangjingFeatureError",
    "CangjingPage",
    "SectBorrowResult",
]
