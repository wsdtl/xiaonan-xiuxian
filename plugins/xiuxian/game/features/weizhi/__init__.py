"""位置查看玩法微服务。"""

from plugins.xiuxian.game.core.character import CharacterPublicProfile

from .contracts import (
    StatusView,
    CompanionView,
    CurrentPositionView,
    NearbyCultivatorPage,
    NearbyCultivatorView,
    NearbyOverview,
    NearbyWorldLocation,
    NearbyWorldLocations,
    PositionAction,
)
from .service import PositionFeature

__all__ = [
    "CharacterPublicProfile",
    "CompanionView",
    "CurrentPositionView",
    "StatusView",
    "NearbyCultivatorPage",
    "NearbyCultivatorView",
    "NearbyOverview",
    "NearbyWorldLocation",
    "NearbyWorldLocations",
    "PositionAction",
    "PositionFeature",
]
