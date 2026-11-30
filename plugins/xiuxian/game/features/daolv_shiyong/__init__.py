"""道侣使用玩法：独立解析与规则，不共用玩家使用档案。"""

from .contracts import (
    DaolvShiyongConflictError,
    DaolvShiyongError,
    DaolvShiyongResult,
)
from .service import DaolvShiyongFeature

from .failures import CompanionUseFailure, CompanionUseUnknown

__all__ = [
    "CompanionUseFailure",
    "CompanionUseUnknown",
    "DaolvShiyongConflictError",
    "DaolvShiyongError",
    "DaolvShiyongFeature",
    "DaolvShiyongResult",
]
