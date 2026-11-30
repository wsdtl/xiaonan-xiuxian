"""采矿玩法微服务的稳定公共契约；复用公共采集链路。"""

from __future__ import annotations

from .._gathering import (
    GatheredItem,
    GatheringFeatureError,
    GatheringProgress,
    GatheringSettlement,
    GatheringStarted,
    GatheringUserSummary,
)


class OreGatheringFeatureError(GatheringFeatureError):
    """采矿玩法无法完成请求。"""


__all__ = [
    "GatheredItem",
    "GatheringFeatureError",
    "GatheringProgress",
    "GatheringSettlement",
    "GatheringStarted",
    "GatheringUserSummary",
    "OreGatheringFeatureError",
]
