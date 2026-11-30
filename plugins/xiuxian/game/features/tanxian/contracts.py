"""普通探险玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.exploration import (
    ExplorationProgress,
    ExplorationSettlement,
    ExplorationStarted,
    ExplorationUserSummary,
)


class ExplorationFeatureError(RuntimeError):
    """普通探险玩法无法完成请求。"""

    def __init__(self, code: str, *, location: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.location = location


ExplorationKind = Literal["started", "progress", "settlement"]


@dataclass(frozen=True)
class ExplorationEntry:
    """一次根命令进入后的结果；分支合规由玩法判定。"""

    kind: ExplorationKind
    started: ExplorationStarted | None = None
    progress: ExplorationProgress | None = None
    settlement: ExplorationSettlement | None = None


__all__ = [
    "ExplorationEntry",
    "ExplorationFeatureError",
    "ExplorationProgress",
    "ExplorationSettlement",
    "ExplorationStarted",
    "ExplorationUserSummary",
]
