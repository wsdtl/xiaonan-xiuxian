"""闭关玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.retreat import (
    RetreatInsight,
    RetreatProgress,
    RetreatSettlement,
    RetreatStarted,
    RetreatUserSummary,
)


class RetreatFeatureError(RuntimeError):
    """闭关玩法无法完成请求。"""

    def __init__(self, code: str, *, location: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.location = location


RetreatKind = Literal["started", "progress", "settlement"]


@dataclass(frozen=True)
class RetreatEntry:
    """一次根命令进入后的结果；分支合规由玩法判定。"""

    kind: RetreatKind
    started: RetreatStarted | None = None
    progress: RetreatProgress | None = None
    settlement: RetreatSettlement | None = None


__all__ = [
    "RetreatEntry",
    "RetreatFeatureError",
    "RetreatInsight",
    "RetreatProgress",
    "RetreatSettlement",
    "RetreatStarted",
    "RetreatUserSummary",
]
