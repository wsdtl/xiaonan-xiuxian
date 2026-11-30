"""道侣结交玩法微服务。"""

from .contracts import (
    CompanionAccessError,
    CompanionAction,
    CompanionConversation,
    CompanionFarewellRequest,
    CompanionFarewellResult,
    CompanionGiftRequest,
    CompanionGiftResult,
    CompanionInteractionError,
    CompanionInvitationRequest,
    CompanionInvitationResult,
    CompanionRosterView,
    CompanionView,
)
from .service import CompanionInteractionFeature

from plugins.xiuxian.game.core.companion import (
    CompanionFailure,
    CompanionUnknownFailure,
)

__all__ = [
    "CompanionFailure",
    "CompanionUnknownFailure",

    "CompanionAccessError",
    "CompanionAction",
    "CompanionConversation",
    "CompanionFarewellRequest",
    "CompanionFarewellResult",
    "CompanionGiftRequest",
    "CompanionGiftResult",
    "CompanionInteractionError",
    "CompanionInteractionFeature",
    "CompanionInvitationRequest",
    "CompanionInvitationResult",
    "CompanionRosterView",
    "CompanionView",
]
