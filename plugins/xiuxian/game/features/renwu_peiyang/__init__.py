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

__all__ = [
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
