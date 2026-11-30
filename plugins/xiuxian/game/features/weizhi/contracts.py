"""位置查看玩法微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping


from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.companion import LocalCultivator
from plugins.xiuxian.game.core.world import LocationView


@dataclass(frozen=True)
class PositionAction:
    action_id: str
    command: str
    behavior: str
    style: str
    destination: str = ""
    function: str = ""
    label: str = ""


@dataclass(frozen=True)
class CurrentPositionView:
    location: LocationView
    local_cultivators: tuple[LocalCultivator, ...]
    active_companion: LocalCultivator | None
    altitude_unit: str
    space_type: str = "地表"
    space_name: str = ""


@dataclass(frozen=True)
class StatusView:
    place_name: str
    terrain: str
    xy: tuple[int, int]
    space_type: str
    space_name: str
    states: tuple[str, ...]
    guards: tuple[str, ...]


@dataclass(frozen=True)
class CompanionView:
    """道侣实例的公开视图：只看状态，不带突破记录与备药（局内状态归战斗）。"""

    companion_id: str
    name: str
    realm_name: str
    level: int
    experience: int
    attributes: Mapping[str, int | float]
    resources: Mapping[str, int | float]
    weapon_name: str
    weapon_level: int
    weapon_experience: int = 0
    race: str = ""
    #: 道侣定稿图（static/…）；个人页把它放在最前。
    picture: str = ""
    weapon_momentum_tiers: tuple[int, int] | None = None


@dataclass(frozen=True)
class NearbyCultivatorView:
    game_user_id: str
    name: str
    gender: str
    realm_name: str
    level: int
    states: tuple[str, ...]
    direction: str
    distance_li: int | None
    team_count: int = 0
    sect_follow_count: int = 0
    follows_sect: bool = False
    fellowship_conflict: bool = False


@dataclass(frozen=True)
class NearbyCultivatorPage:
    local_cultivators: tuple[LocalCultivator, ...]
    active_companion: LocalCultivator | None
    cultivators: tuple[NearbyCultivatorView, ...]
    truncated: bool
    visible_count: int
    space_type: str = "地表"


@dataclass(frozen=True)
class NearbyWorldLocation:
    name: str
    region: str
    terrain: str
    functions: tuple[str, ...]
    direction: str
    distance_li: int


@dataclass(frozen=True)
class NearbyWorldLocations:
    values: tuple[NearbyWorldLocation, ...]


@dataclass(frozen=True)
class NearbyOverview:
    current: CurrentPositionView
    visiting_cultivator_count: int
    locations: tuple[NearbyWorldLocation, ...]


NearbyKind = Literal["overview", "locations", "cultivators", "error"]


@dataclass(frozen=True)
class NearbyQueryResult:
    """一次附近查询的分支结果。"""

    kind: NearbyKind
    overview: NearbyOverview | None = None
    locations: NearbyWorldLocations | None = None
    cultivators: NearbyCultivatorPage | None = None


__all__ = [
    "CurrentPositionView",
    "StatusView",
    "NearbyCultivatorPage",
    "NearbyCultivatorView",
    "NearbyOverview",
    "NearbyWorldLocation",
    "NearbyWorldLocations",
    "PositionAction",
]
