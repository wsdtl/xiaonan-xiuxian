"""采矿玩法微服务的稳定公共契约；实现复用采药的同一套采集链路。"""

from __future__ import annotations

from plugins.xiuxian.game.features.caiyao.contracts import (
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
