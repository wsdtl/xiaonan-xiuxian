"""采集核心微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from plugins.xiuxian.game.core.innate_treasure import InnateTreasureActivation


MINIMUM_TREASURE_BONUS = 1


class GatheringError(RuntimeError):
    """采集无法完成请求。"""


class GatheringStateError(GatheringError):
    """采集持久化状态不符合契约。"""


class GatheringInactiveError(GatheringStateError):
    """当前没有进行中的采集。"""


class GatheringConflictError(GatheringError):
    """参与者、位置或资产状态已经发生变化。"""

    def __init__(self, detail: str, *, code: str = "conflict") -> None:
        super().__init__(detail)
        self.code = code


class GatheringLeaderRequiredError(GatheringError):
    """集体采集只能由领队统一结束。"""


@dataclass(frozen=True)
class GatheringSession:
    owner: str
    session_id: str
    value: Mapping[str, object]


@dataclass(frozen=True)
class GatheringModeStatus:
    kind: str
    resource_category: str
    state_id: str
    unit_seconds: int
    maximum_units: int
    maximum_seconds: int
    active_seconds: int
    draws_per_unit: int
    quantity_per_draw: int


@dataclass(frozen=True)
class GatheringStatus:
    initialized: bool
    modes: tuple[GatheringModeStatus, ...]


@dataclass(frozen=True)
class GatheringStartCommand:
    kind: str
    owner_user_id: str
    request_id: str
    participant_user_ids: tuple[str, ...]
    seed: int | None = None
    started_at: datetime | None = None
    use_pity: bool = True
    hosting_units: int | None = None


@dataclass(frozen=True)
class GatheringStarted:
    kind: str
    session_id: str
    place_name: str
    terrain: str
    participant_count: int
    gathering_unit_count: int
    started_at: datetime
    maximum_ends_at: datetime
    replayed: bool
    #: 同行道侣数（正式名单里「并肩」的那部分）。
    companion_count: int = 0
    #: 人物数：参与用户对应的主角人数，规划时显式给出，不在展示层相减。
    character_count: int = 0
    active_seconds: int = 0
    pity_remaining: int = 0
    pity_triggered: bool = False


@dataclass(frozen=True)
class GatheredItem:
    item_id: str
    grade_id: str
    quantity: int


@dataclass(frozen=True)
class GatheringProgress:
    kind: str
    session_id: str
    place_name: str
    terrain: str
    participant_count: int
    remaining_seconds: int
    maximum_reached: bool
    settled: bool
    can_end: bool
    group_quantity: int
    own_items: tuple[GatheredItem, ...]
    companion_count: int = 0
    #: 本场总劳动力单位（玩家 1 + 有血气道侣 1）。
    labor_count: int = 0


@dataclass(frozen=True)
class GatheringUserSummary:
    game_user_id: str
    character_name: str
    assisting_companion_name: str
    items: tuple[GatheredItem, ...]
    treasure_activation: InnateTreasureActivation | None = None
    assisting_companion_id: str = ""
    treasure_ratio: float | None = None

    @property
    def minimum_treasure_bonus(self) -> int:
        return MINIMUM_TREASURE_BONUS if self.treasure_ratio and self.treasure_ratio > 0 else 0


@dataclass(frozen=True)
class GatheringSettlement:
    kind: str
    session_id: str
    place_name: str
    terrain: str
    participant_count: int
    total_quantity: int
    users: tuple[GatheringUserSummary, ...]
    settled_at: datetime
    replayed: bool
    #: 本场总劳动力单位（玩家 1 + 有血气道侣 1）。
    labor_count: int = 0
    completed_units: int = 1

    @property
    def settlement_count(self) -> int:
        return self.labor_count * self.completed_units

    @property
    def companion_count(self) -> int:
        """本次结算实际带入的同行道侣数，按用户结果统计。"""

        return sum(1 for user in self.users if user.assisting_companion_name)


__all__ = [
    "GatheredItem",
    "GatheringConflictError",
    "GatheringError",
    "GatheringLeaderRequiredError",
    "GatheringModeStatus",
    "GatheringProgress",
    "GatheringSettlement",
    "GatheringStartCommand",
    "GatheringStarted",
    "GatheringStateError",
    "GatheringStatus",
    "GatheringUserSummary",
]
