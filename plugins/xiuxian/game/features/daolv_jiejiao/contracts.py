"""道侣结交玩法的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from plugins.xiuxian.game.core.asset import AssetGrade
from plugins.xiuxian.game.core.companion import (
    ActiveCompanion,
    CompanionDefinition,
    CompanionInstance,
    CompanionRelation,
)
from plugins.xiuxian.game.core.item_catalog import ItemDetail


class CompanionInteractionError(RuntimeError):
    """道侣结交请求无法完成。"""

    def __init__(
        self,
        message: str = "",
        *,
        reason: str = "",
        values: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message or reason)
        self.reason = reason
        self.values = dict(values or {})


class CompanionAccessError(CompanionInteractionError):
    """目标道侣当前不在玩家身边或不可交互。"""


@dataclass(frozen=True)
class CompanionAction:
    action_id: str
    command: str
    behavior: str
    style: str


@dataclass(frozen=True)
class CompanionView:
    definition: CompanionDefinition
    relation: CompanionRelation
    active: ActiveCompanion | None
    has_relation: bool
    is_active: bool
    can_invite: bool
    invitation_affection: Decimal


@dataclass(frozen=True)
class CompanionRosterView:
    definition: CompanionDefinition
    relation: CompanionRelation
    is_active: bool
    level: int
    realm_name: str
    at_location: bool
    can_invite: bool


@dataclass(frozen=True)
class CompanionConversation:
    view: CompanionView
    line: str


@dataclass(frozen=True)
class CompanionGiftRequest:
    game_user_id: str
    request_id: str
    companion: str
    item: str
    grade: str
    quantity: int


@dataclass(frozen=True)
class CompanionGiftTreasure:
    name: str
    affection_before: Decimal | None = None
    affection_after: Decimal | None = None
    historical_summary: str = ""


@dataclass(frozen=True)
class CompanionGiftResult:
    view: CompanionView
    item: ItemDetail
    grade: AssetGrade | None
    quantity: int
    base_affection: Decimal
    accepted: bool
    preference: str
    preference_multiplier: Decimal
    dialogue: str | None
    affection_gain: Decimal
    affection_before: Decimal
    affection_after: Decimal
    reward_item: ItemDetail | None
    reward_grade: AssetGrade | None
    reward_quantity: int
    first_full: bool
    replayed: bool
    treasure_activation: CompanionGiftTreasure | None = None


@dataclass(frozen=True)
class CompanionInvitationRequest:
    game_user_id: str
    request_id: str
    companion: str


@dataclass(frozen=True)
class CompanionInvitationResult:
    view: CompanionView
    instance: CompanionInstance
    dialogue: str
    first_invitation: bool
    already_active: bool
    replayed: bool


@dataclass(frozen=True)
class CompanionFarewellRequest:
    game_user_id: str
    request_id: str
    companion: str


@dataclass(frozen=True)
class CompanionFarewellResult:
    definition: CompanionDefinition
    dialogue: str
    replayed: bool


__all__ = [
    "CompanionAccessError",
    "CompanionAction",
    "CompanionConversation",
    "CompanionFarewellRequest",
    "CompanionFarewellResult",
    "CompanionGiftRequest",
    "CompanionGiftResult",
    "CompanionInteractionError",
    "CompanionInvitationRequest",
    "CompanionInvitationResult",
    "CompanionView",
]
