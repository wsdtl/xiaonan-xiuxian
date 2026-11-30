"""玩家切磋核心微服务。"""

from .contracts import DuelChallenge, DuelError, DuelResult, DuelStartCommand
from .service import DuelService


from .failures import (
    DuelFailure,
    DuelUnknown,
)

from .failures import TargetMissing

__all__ = [
    "TargetMissing",
    "DuelFailure",
    "DuelUnknown",
    "DuelChallenge",
    "DuelError",
    "DuelResult",
    "DuelService",
    "DuelStartCommand",
]
