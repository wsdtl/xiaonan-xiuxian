"""世界功能对外公开的数据契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.data import JsonDataError

#: 三类炼制设施/事务的类别名；顺序即设施页与炼制环境的列举顺序。
CRAFT_KINDS: tuple[str, ...] = ("炼器", "炼丹", "炼阵")
CraftKind = Literal[*CRAFT_KINDS]


@dataclass(frozen=True)
class WorldFeatureDefinitions:
    contents: Mapping[str, tuple[str, ...]]
    requirements: Mapping[str, tuple[tuple[str, ...], tuple[str, ...]]]
    config_functions: frozenset[str]


@dataclass(frozen=True)
class WorldStatus:
    initialized: bool
    location_count: int
    region_count: int
    road_count: int
    terrain_cell_count: int
    journey_realm_count: int


@dataclass(frozen=True)
class CraftFacility:
    """地点自带的唯一炼制设施；只保存材料节省，不保存 NPC 或档位。"""

    category: str
    name: str
    material_saving_bp: int = 0

    def saving_label(self) -> str:
        return f"{self.material_saving_bp / 100:.2f}%"


WorldQueryReason = Literal["地点不存在", "坐标越界", "已在目的地", "路线不可达"]


class WorldQueryError(JsonDataError):
    """世界查询被拒绝时返回可供调用者解释的地图事实。"""

    def __init__(
        self,
        reason: WorldQueryReason,
        detail: str,
        *,
        name: str = "",
        xy: tuple[int, int] | None = None,
        origin_xy: tuple[int, int] | None = None,
    ) -> None:
        super().__init__(detail)
        self.reason = reason
        self.name = name
        self.xy = xy
        self.origin_xy = origin_xy


@dataclass(frozen=True)
class LocationQuery:
    location_name: str = ""
    xy: tuple[int, int] | None = None


@dataclass(frozen=True)
class LocationView:
    location_key: str
    location_name: str
    xy: tuple[int, int]
    region: str
    terrain: str
    environment_id: str
    altitude: int
    available_functions: tuple[str, ...]
    plant_pool: tuple[str, ...]
    mineral_pool: tuple[str, ...]
    companion_pool: tuple[str, ...]
    enemy_pool: tuple[str, ...]
    enemy_level_range: tuple[int, int] = (1, 60)
    cultivator_tiers: tuple[str, ...] = ()
    beast_tiers: tuple[str, ...] = ()
    cultivator_count: tuple[int, ...] = ()
    beast_count: tuple[int, ...] = ()
    facility: CraftFacility | None = None


@dataclass(frozen=True)
class JourneyQuery:
    origin_xy: tuple[int, int]
    destination: LocationQuery
    realm_id: str


@dataclass(frozen=True)
class JourneyMetrics:
    horizontal_distance_m: int
    road_segment_count: int
    terrain_segment_count: int
    minimum_altitude_m: int
    maximum_altitude_m: int
    total_ascent_m: int
    total_descent_m: int
    maximum_step_ascent_m: int
    maximum_step_descent_m: int
    maximum_uphill_permille: int
    maximum_downhill_permille: int
    weighted_distance_m: int


@dataclass(frozen=True)
class JourneyPassageSegment:
    kind: str
    name: str
    start_xy: tuple[int, int]
    end_xy: tuple[int, int]
    direction: tuple[int, int]
    horizontal_distance_m: int


@dataclass(frozen=True)
class JourneyPassageWording:
    road: str
    terrain: str
    direction: str


@dataclass(frozen=True)
class JourneyNarrative:
    departure: str
    en_route: str
    arrival: str
    passages: tuple[JourneyPassageWording, ...]
    more_passages: bool
    via_locations: tuple[str, ...]
    more_via_locations: bool
    terrain_turn: str
    ascent_word: str
    altitude_word: str
    rounded_distance: int


@dataclass(frozen=True)
class JourneyPlan:
    origin: LocationView
    destination: LocationView
    realm_id: str
    realm_name: str
    travel_method: str
    route: tuple[tuple[int, int], ...]
    passages: tuple[JourneyPassageSegment, ...]
    via_locations: tuple[str, ...]
    metrics: JourneyMetrics
    narrative: JourneyNarrative


@dataclass(frozen=True)
class MapCoordinateBand:
    y: int
    x_ranges: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class MapTerrainZone:
    name: str
    terrain: str
    bounds: tuple[int, int, int, int]
    label_xy: tuple[int, int]
    cell_count: int
    coordinate_bands: tuple[MapCoordinateBand, ...]


@dataclass(frozen=True)
class MapRegion:
    name: str
    category: str
    description: str
    bounds: tuple[int, int, int, int]
    label_xy: tuple[int, int]
    cell_count: int
    altitude_range: tuple[int, int]
    coordinate_bands: tuple[MapCoordinateBand, ...]
    terrain_zones: tuple[str, ...]


@dataclass(frozen=True)
class MapLocation:
    key: str
    name: str
    description: str
    xy: tuple[int, int]
    region: str
    terrain: str
    altitude: int
    available_functions: tuple[str, ...]


@dataclass(frozen=True)
class MapRoad:
    road_type: str
    start_key: str
    end_key: str
    start: str
    end: str
    coordinates: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class WorldMapView:
    schema: str
    version: int
    name: str
    description: str
    birthplace_key: str
    birthplace: str
    bounds: tuple[int, int, int, int]
    cell_size_meters: int
    altitude_range: tuple[int, int]
    #: 海拔单位（取自地势数据，如「米」）：页面照印，不写死。
    altitude_unit: str
    surface: tuple[tuple[int, ...], ...]
    regions: tuple[MapRegion, ...]
    terrain_zones: tuple[MapTerrainZone, ...]
    locations: tuple[MapLocation, ...]
    roads: tuple[MapRoad, ...]


__all__ = [
    "CRAFT_KINDS",
    "CraftKind",
    "JourneyMetrics",
    "JourneyPassageSegment",
    "JourneyPlan",
    "JourneyQuery",
    "LocationQuery",
    "LocationView",
    "MapCoordinateBand",
    "MapLocation",
    "MapRegion",
    "MapRoad",
    "MapTerrainZone",
    "WorldMapView",
    "WorldQueryError",
    "WorldQueryReason",
    "WorldStatus",
]
