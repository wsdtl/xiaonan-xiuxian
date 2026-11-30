"""婚配（生育）玩法微服务。"""

from __future__ import annotations

from .contracts import (
    BirthAsk,
    BirthDeniedError,
    BirthRequestView,
    BirthRespond,
    BirthResult,
    BirthView,
    HunpeiError,
    Newborn,
)
from .service import HunpeiFeature
from .store import BirthRequestRow, BirthRequestStore

from .failures import BirthFailure, BirthUnknown

__all__ = [
    "BirthFailure",
    "BirthUnknown",
    "BirthAsk",
    "BirthDeniedError",
    "BirthRequestRow",
    "BirthRequestStore",
    "BirthRequestView",
    "BirthRespond",
    "BirthResult",
    "BirthView",
    "HunpeiError",
    "HunpeiFeature",
    "Newborn",
]
