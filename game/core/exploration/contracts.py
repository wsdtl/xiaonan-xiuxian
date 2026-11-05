"""探险核心微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from game.core.innate_treasure import InnateTreasureActivation


class ExplorationError(RuntimeError):
    """探险无法完成请求。"""


class ExplorationStateError(ExplorationError):
    """探险持久化状态不符合契约。"""


class ExplorationConflictError(ExplorationError):
    """人物、位置或物资状态已发生冲突。"""


class ExplorationNotFinishedError(ExplorationError):
    """探险尚未到实际结束时间。"""


class ExplorationLeaderRequiredError(ExplorationError):
    """集体探险只能由领队完成结算。"""


@dataclass(frozen=True)
class ExplorationStatus:
    initialized: bool
    seconds_per_battle: int
    maximum_battles: int
    action_limit: int


@dataclass(frozen=True)
class ExplorationStartCommand:
    owner_user_id: str
    request_id: str
    participant_user_ids: tuple[str, ...]
    seed: int | None = None
    started_at: datetime | None = None


@dataclass(frozen=True)
class ExplorationStarted:
    session_id: str
    location_name: str
    participant_count: int
    formal_unit_count: int
    battle_count: int
    started_at: datetime
    ends_at: datetime
    replayed: bool
    #: 同行道侣数（正式名单里「并肩」的那部分）。
    companion_count: int = 0
    #: 人物数：参与用户对应的主角人数，规划时显式给出，不在展示层相减。
    character_count: int = 0


@dataclass(frozen=True)
class ExplorationProgress:
    session_id: str
    location_name: str
    unlocked_battles: int
    total_battles: int
    remaining_seconds: int
    ended: bool
    surviving_allies: int
    defeated_enemies: int
    spirit_stones: int
    item_quantity: int
    can_settle: bool
    companion_count: int = 0
    #: 当前存活按「用户 / 道侣」显式拆开，展示层不再拿总数拆。
    surviving_users: int = 0
    surviving_companions: int = 0
    remaining_battles: int = 0


@dataclass(frozen=True)
class ExplorationCharacterSummary:
    name: str
    companion: bool
    health: float
    spirit: float
    soul: float
    alive: bool
    weapon_experience: int
    injury_changes: tuple[tuple[str, int, int], ...] = ()
    injuries: tuple[tuple[str, int], ...] = ()
    health_max: float = 0.0
    spirit_max: float = 0.0
    soul_max: float = 0.0


@dataclass(frozen=True)
class ExplorationUserSummary:
    game_user_id: str
    character_name: str
    characters: tuple[ExplorationCharacterSummary, ...]
    consumed: tuple[tuple[str, str, int], ...]
    drops: tuple[tuple[str, str, int], ...]
    spirit_stones: int
    treasure_activation: InnateTreasureActivation | None = None
    #: 本场掉落的武器实例：(编号, 器阶, 等级)。实例在结算时才真正生成。
    weapons: tuple[tuple[str, str, int], ...] = ()


@dataclass(frozen=True)
class ExplorationSettlement:
    session_id: str
    location_name: str
    battle_count: int
    defeated_enemies: int
    participant_count: int
    total_spirit_stones: int
    total_item_quantity: int
    users: tuple[ExplorationUserSummary, ...]
    settled_at: datetime
    replayed: bool
    #: 这一轮本来有几场（提前结束时用来报「已结算 N/M 场」）。
    total_battles: int = 0
    #: 提前结束（没跑满就停）：战果与奖励一概不计，只把人放出来。
    early: bool = False
    #: 本轮已结算战斗对应的非资产战报编号，按场次顺序。
    battle_report_ids: tuple[str, ...] = ()
    #: 还没结算的场次；领域层算好，展示层不再相减。
    remaining_battles: int = 0

    @property
    def companion_count(self) -> int:
        """本次结算实际带入的同行道侣数，按角色标记统计。"""

        return sum(
            1
            for user in self.users
            for character in user.characters
            if character.companion
        )


__all__ = [
    "ExplorationCharacterSummary",
    "ExplorationConflictError",
    "ExplorationError",
    "ExplorationLeaderRequiredError",
    "ExplorationNotFinishedError",
    "ExplorationProgress",
    "ExplorationSettlement",
    "ExplorationStartCommand",
    "ExplorationStarted",
    "ExplorationStateError",
    "ExplorationStatus",
    "ExplorationUserSummary",
]
