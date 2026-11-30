"""人物培养玩法微服务。"""

from .contracts import (
    BreakthroughCandidate,
    BreakthroughOffer,
    CharacterBreakthroughRequest,
    CharacterBreakthroughResult,
    CharacterCultivationConflictError,
    CharacterCultivationFeatureError,
    CharacterEquipRequest,
    CharacterEquipResult,
    CharacterLawRequest,
    CharacterLawResult,
    WeaponGiftResult,
)
from .service import CharacterCultivationFeature

from .failures import WeaponFailure, WeaponUnknown

__all__ = [
    "WeaponFailure",
    "WeaponUnknown",
    "BreakthroughCandidate",
    "BreakthroughOffer",
    "CharacterBreakthroughRequest",
    "CharacterBreakthroughResult",
    "CharacterCultivationConflictError",
    "CharacterCultivationFeature",
    "CharacterCultivationFeatureError",
    "CharacterEquipRequest",
    "CharacterEquipResult",
    "CharacterLawRequest",
    "CharacterLawResult",
    "WeaponGiftResult",
]
