"""采矿玩法微服务；复用公共采集链路，这里只做绑定。"""

from .contracts import (
    GatheredItem,
    GatheringProgress,
    GatheringSettlement,
    GatheringStarted,
    GatheringUserSummary,
    OreGatheringFeatureError,
)
from .service import OreGatheringFeature

__all__ = [
    "GatheredItem",
    "GatheringProgress",
    "GatheringSettlement",
    "GatheringStarted",
    "GatheringUserSummary",
    "OreGatheringFeature",
    "OreGatheringFeatureError",
]
