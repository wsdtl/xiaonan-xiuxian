"""玩家资产赠送核心微服务。"""

from .contracts import GiftError, GiftResult, GiftSendCommand
from .service import GiftService


from .failures import (
    GiftFailure,
    GiftUnknown,
)

__all__ = [
    "GiftFailure",
    "GiftUnknown",
    "GiftError",
    "GiftResult",
    "GiftSendCommand",
    "GiftService",
]
