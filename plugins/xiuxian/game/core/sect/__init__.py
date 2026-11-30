"""宗门共享关系核心微服务。"""

from .contracts import (
    PublicSectFollowState,
    SectConflictError,
    SectError,
    SectFollowMembership,
    SectFollowSnapshot,
    SectInvitation,
    SectMember,
    SectServiceStatus,
    SectSnapshot,
)
from .service import SectService

from .failures import InvitationMissing, NotMember, NotSurface, SectChanged, SectFailure, TargetBusy, TargetMissing, TargetNotFound

__all__ = [
    "InvitationMissing",
    "NotMember",
    "NotSurface",
    "SectChanged",
    "SectFailure",
    "TargetBusy",
    "TargetMissing",
    "TargetNotFound",

    "PublicSectFollowState",
    "SectConflictError",
    "SectError",
    "SectFollowMembership",
    "SectFollowSnapshot",
    "SectInvitation",
    "SectMember",
    "SectService",
    "SectServiceStatus",
    "SectSnapshot",
]
