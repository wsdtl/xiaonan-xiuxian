"""采矿玩法微服务；实现复用采药的同一套采集链路，这里只做绑定。"""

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
