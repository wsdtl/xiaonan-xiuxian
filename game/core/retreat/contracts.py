"""闭关核心微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from game.core.growth.contracts import UnitResources
from game.core.innate_treasure import InnateTreasureActivation


class RetreatError(RuntimeError):
    """闭关无法完成请求。"""


class RetreatStateError(RetreatError):
    """闭关持久化状态不符合契约。"""


class RetreatConflictError(RetreatError):
    """参与者、位置或资产状态已经发生变化。"""


class RetreatLeaderRequiredError(RetreatError):
    """集体闭关只能由领队带领出关。"""


@dataclass(frozen=True)
class RetreatStatus:
    initialized: bool
    seconds_per_round: int
    maximum_rounds: int
    maximum_seconds: int
    insight_probability: float
    soul_insight_probability: float = 0.0


@dataclass(frozen=True)
class RetreatStartCommand:
    owner_user_id: str
    request_id: str
    participant_user_ids: tuple[str, ...]
    seed: int | None = None
    started_at: datetime | None = None


@dataclass(frozen=True)
class RetreatStarted:
    session_id: str
    location_name: str
    participant_count: int
    formal_character_count: int
    maximum_rounds: int
    started_at: datetime
    maximum_ends_at: datetime
    replayed: bool
    #: 同行道侣数（正式名单里「并肩」的那部分）。
    companion_count: int = 0
    #: 人物数：参与用户对应的主角人数，规划时显式给出，不在展示层相减。
    character_count: int = 0


@dataclass(frozen=True)
class RetreatInsight:
    round_number: int
    content_id: str
    grade_id: str
    outcome: str | None = None
    category: str = "功法"


@dataclass(frozen=True)
class RetreatProgress:
    session_id: str
    location_name: str
    participant_count: int
    completed_rounds: int
    maximum_rounds: int
    remaining_seconds: int
    maximum_reached: bool
    settled: bool
    can_end: bool
    group_insight_count: int
    own_insights: tuple[RetreatInsight, ...]
    companion_count: int = 0
    remaining_rounds: int = 0


@dataclass(frozen=True)
class RetreatCharacterSummary:
    name: str
    companion: bool
    experience_gained: int
    level_before: int
    level_after: int
    resources: UnitResources
    injury_changes: tuple[tuple[str, int, int], ...] = ()
    injuries: tuple[tuple[str, int], ...] = ()

    @property
    def health(self) -> float:
        return self.resources.health

    @property
    def spirit(self) -> float:
        return self.resources.spirit

    @property
    def soul(self) -> float:
        return self.resources.soul

    @property
    def health_max(self) -> float:
        return self.resources.health_max

    @property
    def spirit_max(self) -> float:
        return self.resources.spirit_max

    @property
    def soul_max(self) -> float:
        return self.resources.soul_max


@dataclass(frozen=True)
class RetreatUserSummary:
    game_user_id: str
    character_name: str
    characters: tuple[RetreatCharacterSummary, ...]
    insights: tuple[RetreatInsight, ...]
    treasure_activation: InnateTreasureActivation | None = None


@dataclass(frozen=True)
class RetreatSettlement:
    session_id: str
    location_name: str
    completed_rounds: int
    maximum_rounds: int
    participant_count: int
    users: tuple[RetreatUserSummary, ...]
    settled_at: datetime
    replayed: bool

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
    "RetreatCharacterSummary",
    "RetreatConflictError",
    "RetreatError",
    "RetreatInsight",
    "RetreatLeaderRequiredError",
    "RetreatProgress",
    "RetreatSettlement",
    "RetreatStartCommand",
    "RetreatStarted",
    "RetreatStateError",
    "RetreatStatus",
    "RetreatUserSummary",
]
