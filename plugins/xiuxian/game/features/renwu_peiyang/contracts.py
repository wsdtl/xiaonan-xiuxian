"""人物培养玩法的稳定请求与结果。"""

from __future__ import annotations

from dataclasses import dataclass

from plugins.xiuxian.game.core.character import CharacterBreakthroughPreview, CharacterProfile
from plugins.xiuxian.game.core.innate_treasure import InnateTreasureActivation


class CharacterCultivationFeatureError(ValueError):
    """人物培养输入或当前状态不允许完成请求。"""

    def __init__(self, message: str = "", *, code: str = "", subject: str = "", minimum: int = 0) -> None:
        super().__init__(message or code)
        self.code = code
        self.subject = subject
        self.minimum = minimum


class CharacterCultivationConflictError(RuntimeError):
    """人物培养期间相关状态已经变化。"""

    def __init__(self, detail: str, *, code: str = "") -> None:
        super().__init__(detail)
        self.code = code


@dataclass(frozen=True)
class CharacterEquipRequest:
    game_user_id: str
    request_id: str
    category: str
    content: str
    grade: str
    slot: int


@dataclass(frozen=True)
class CharacterUseTarget:
    """一件可“使用”的构筑：编号、显示名、类别与可选位置。"""

    item_id: str
    name: str
    category: str
    slots: tuple[int, ...]


@dataclass(frozen=True)
class CharacterBreakthroughRequest:
    game_user_id: str
    request_id: str
    medicine: str = ""


@dataclass(frozen=True)
class CharacterLawRequest:
    game_user_id: str
    request_id: str
    law: str
    slot: int


@dataclass(frozen=True)
class BreakthroughCandidate:
    """一颗候选突破丹：编号是句柄、名称只作显示，永久属性照数据原样带出。"""

    medicine_id: str
    name: str
    permanent: tuple[tuple[str, int | float], ...] = ()


@dataclass(frozen=True)
class BreakthroughOffer:
    """「能不能突破、下一境界是什么、本境界有哪些丹可用」——查看页与失败卡共用一份。"""

    preview: CharacterBreakthroughPreview
    candidates: tuple[BreakthroughCandidate, ...] = ()


@dataclass(frozen=True)
class CharacterEquipResult:
    profile: CharacterProfile
    category: str
    slot: int
    content_name: str
    replayed: bool
    treasure_activation: InnateTreasureActivation | None = None


@dataclass(frozen=True)
class CharacterBreakthroughResult:
    profile: CharacterProfile
    #: 无丹突破时名称与品级均为空文本。
    medicine_name: str
    #: 消耗的那份丹药的品级。品级是实例级事实，消耗的是具体哪一品必须露出来。
    medicine_grade: str
    realm_name: str
    replayed: bool
    treasure_name: str = ""
    treasure_minimum: int = 1


@dataclass(frozen=True)
class CharacterLawResult:
    #: 当前人物面板，独立于以下原事务事实。
    profile: CharacterProfile
    law_name: str
    slot: int
    replayed: bool
    #: 原事务的武器实例。
    weapon_uid: str


@dataclass(frozen=True)
class WeaponGiftResult:
    target_user_id: str
    target_name: str
    weapon_uid: str
    content_id: str
    weapon_name: str
    replayed: bool


__all__ = [
    "BreakthroughCandidate",
    "BreakthroughOffer",
    "CharacterBreakthroughRequest",
    "CharacterBreakthroughResult",
    "CharacterCultivationConflictError",
    "CharacterCultivationFeatureError",
    "CharacterEquipRequest",
    "CharacterEquipResult",
    "CharacterLawRequest",
    "CharacterLawResult",
    "WeaponGiftResult",
    "CharacterUseTarget",
]
