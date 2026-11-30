"""创建人物玩法微服务。"""

from .contracts import (
    CharacterExistsError,
    CreateCharacterError,
    CreateCharacterFormatError,
    CreateCharacterRequest,
    CreateCharacterResult,
    InvalidCreateCharacterError,
)
from .service import CreateCharacterFeature

from .failures import CharacterFailure, CreationUnknown

__all__ = [
    "CharacterFailure",
    "CreationUnknown",
    "CharacterExistsError",
    "CreateCharacterError",
    "CreateCharacterFeature",
    "CreateCharacterFormatError",
    "CreateCharacterRequest",
    "CreateCharacterResult",
    "InvalidCreateCharacterError",
]
