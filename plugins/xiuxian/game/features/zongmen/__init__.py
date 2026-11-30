"""宗门关系玩法微服务。"""

from .contracts import (
    SectAction,
    SectFeatureError,
    SectMemberView,
    SectOperationResult,
    SectPage,
)
from .service import SectFeature

from plugins.xiuxian.game.core.sect import SectChanged, SectFailure

__all__ = [
    "SectChanged",
    "SectFailure",

    "SectAction",
    "SectFeature",
    "SectFeatureError",
    "SectMemberView",
    "SectOperationResult",
    "SectPage",
]
