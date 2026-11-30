"""宗门同行玩法微服务。"""

from .contracts import (
    SectFollowAction,
    SectFollowFeatureError,
    SectFollowMemberView,
    SectFollowPage,
    SectFollowResult,
)
from .service import SectFollowFeature

from .failures import (
    FollowFailure,
    FollowUnknown,
)

__all__ = [
    "FollowFailure",
    "FollowUnknown",
    "SectFollowAction",
    "SectFollowFeature",
    "SectFollowFeatureError",
    "SectFollowMemberView",
    "SectFollowPage",
    "SectFollowResult",
]
