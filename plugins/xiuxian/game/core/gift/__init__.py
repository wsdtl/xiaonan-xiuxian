"""玩家资产赠送核心微服务。"""

from .contracts import GiftError, GiftResult, GiftSendCommand
from .service import GiftService


from .failures import (
    GiftFailure,
    GiftUnknown,
)

from .failures import CharacterMissing, GiftSyntax, InvalidQuantity, ItemAmbiguous, ItemMissing

__all__ = [
    "CharacterMissing",
    "GiftSyntax",
    "InvalidQuantity",
    "ItemAmbiguous",
    "ItemMissing",
    "GiftFailure",
    "GiftUnknown",
    "GiftError",
    "GiftResult",
    "GiftSendCommand",
    "GiftService",
]
