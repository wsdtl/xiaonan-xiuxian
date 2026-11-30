"""世界地点与只读地图功能。"""

from .contracts import (
    CRAFT_KINDS,
    CraftFacility,
    CraftKind,
    JourneyMetrics,
    JourneyPassageSegment,
    JourneyPlan,
    JourneyQuery,
    LocationQuery,
    LocationView,
    MapCoordinateBand,
    MapLocation,
    MapRegion,
    MapRoad,
    MapTerrainZone,
    WorldMapView,
    WorldQueryError,
    WorldQueryReason,
    WorldStatus,
)
from .service import WorldService

#: 世界实体的字段契约所在数据集、数据名与路径。
#: 地点道侣由世界组件提供，道侣领域核心据此校验。
WORLD_CONTRACT_DATASET = "世界字段定义"
WORLD_CONTRACT_NAME = "字段契约"
WORLD_CONTRACT_PATH = "世界/定义/字段契约.json"

__all__ = [
    "CRAFT_KINDS",
    "CraftFacility",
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
    "WORLD_CONTRACT_DATASET",
    "WORLD_CONTRACT_NAME",
    "WORLD_CONTRACT_PATH",
    "WorldMapView",
    "WorldQueryError",
    "WorldQueryReason",
    "WorldService",
    "WorldStatus",
]
