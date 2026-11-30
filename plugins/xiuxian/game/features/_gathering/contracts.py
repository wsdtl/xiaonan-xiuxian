"""采集玩法微服务的稳定公共契约（采药、采矿共用一套实现）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.gathering import (
    GatheredItem,
    GatheringProgress,
    GatheringSettlement,
    GatheringStarted,
    GatheringUserSummary,
)


class GatheringFeatureError(RuntimeError):
    """采集玩法无法完成请求。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


GatheringKind = Literal["started", "progress", "settlement"]


@dataclass(frozen=True)
class GatheringEntry:
    """一次采集根命令的结果；分支合规由玩法判定。"""

    kind: GatheringKind
    started: GatheringStarted | None = None
    progress: GatheringProgress | None = None
    settlement: GatheringSettlement | None = None


class HerbGatheringFeatureError(GatheringFeatureError):
    """采药玩法无法完成请求。"""


__all__ = [
    "GatheredItem",
    "GatheringEntry",
    "GatheringFeatureError",
    "GatheringProgress",
    "GatheringSettlement",
    "GatheringStarted",
    "GatheringUserSummary",
    "HerbGatheringFeatureError",
]
