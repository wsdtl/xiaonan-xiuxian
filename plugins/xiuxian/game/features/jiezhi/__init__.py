"""芥子空间玩法微服务。"""

from .contracts import (
    JiezhiError,
    SpaceAction,
    SpaceBuilding,
    SpaceDefinition,
    SpaceDenial,
    SpaceEntryResult,
    SpaceView,
)
from .failures import failure_for as space_failure
from .service import JiezhiFeature, SPACE_TYPE

__all__ = [
    "JiezhiError",
    "JiezhiFeature",
    "SPACE_TYPE",
    "SpaceAction",
    "SpaceBuilding",
    "SpaceDefinition",
    "SpaceDenial",
    "SpaceEntryResult",
    "SpaceView",
    "space_failure",
]
