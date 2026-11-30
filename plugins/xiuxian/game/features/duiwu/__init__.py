"""玩家队伍玩法微服务。"""

from .contracts import (
    TeamAction,
    TeamFeatureError,
    TeamInvitationView,
    TeamMemberView,
    TeamOperationResult,
    TeamPage,
)
from .service import TeamFeature

from .failures import TeamChanged, TeamFailure

__all__ = [
    "TeamChanged",
    "TeamFailure",
    "TeamAction",
    "TeamFeature",
    "TeamFeatureError",
    "TeamInvitationView",
    "TeamMemberView",
    "TeamOperationResult",
    "TeamPage",
]
