"""托管玩法微服务。"""

from .contracts import HostingFeatureError, HostingResult
from .service import HostingFeature
from .contracts import HostingSession

from .failures import HostingFailure, HostingUnknown

__all__ = [
    "HostingFailure",
    "HostingUnknown",
    "HostingFeature",
    "HostingFeatureError",
    "HostingResult",
    "HostingSession",
]
