"""创建人物玩法的公共输入与结果。"""

from __future__ import annotations

from dataclasses import dataclass


class CreateCharacterError(RuntimeError):
    """创建人物玩法无法完成。"""


class InvalidCreateCharacterError(CreateCharacterError, ValueError):
    """玩家提交的创建信息无效。"""

    def __init__(
        self, message: str = "", *, reason: str = "",
        name_limits: tuple[int, int] = (0, 0), genders: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message or reason)
        self.reason = reason
        self.name_limits = name_limits
        self.genders = genders


class CreateCharacterFormatError(InvalidCreateCharacterError):
    """创建命令的写法不合法。"""


class CharacterExistsError(CreateCharacterError):
    """该用户已经拥有角色。"""


@dataclass(frozen=True)
class CreateCharacterRequest:
    game_user_id: str
    request_id: str
    name: str
    gender: str
    #: 种族（天生那一层）：留空表示用人物规则里的初始种族（基准族人族）。
    race: str = ""


@dataclass(frozen=True)
class CreateCharacterResult:
    game_user_id: str
    name: str
    gender: str
    realm_id: str
    realm_name: str
    location_name: str
    xy: tuple[int, int]
    region: str
    terrain: str
    altitude: int
    initial_items: tuple[tuple[str, str, int], ...]
    replayed: bool
    altitude_unit: str
    race: str = ""
    #: 初始等级——来自人物创建规则，不在展示层硬编码。
    level: int = 1


__all__ = [
    "CharacterExistsError",
    "CreateCharacterError",
    "CreateCharacterFormatError",
    "CreateCharacterRequest",
    "CreateCharacterResult",
    "InvalidCreateCharacterError",
]
