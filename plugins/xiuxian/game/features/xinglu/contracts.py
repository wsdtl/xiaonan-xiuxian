"""即时行路玩法的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.world import (
    JourneyPlan,
    LocationView,
    WorldQueryError,
    WorldQueryReason,
)


class TravelError(RuntimeError):
    """即时行路无法完成。"""


TravelQueryReason = WorldQueryReason | Literal[
    "坐标格式错误", "目的地格式错误", "未建档", "特殊空间", "查询异常"
]


class TravelQueryError(TravelError, ValueError):
    """行路拒绝原因和可供展示的地图查询数据。"""

    def __init__(
        self, reason: TravelQueryReason, *, world_query: WorldQueryError | None = None
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.world_query = world_query


class TravelConflictError(TravelError):
    """人物位置在行路结算前已经改变。"""


@dataclass(frozen=True)
class TravelRequest:
    game_user_id: str
    request_id: str
    destination: str


@dataclass(frozen=True)
class TravelResult:
    plan: JourneyPlan
    participant_user_ids: tuple[str, ...]
    replayed: bool
    altitude_unit: str


__all__ = [
    "TravelConflictError",
    "TravelError",
    "TravelQueryError",
    "TravelRequest",
    "TravelResult",
    "LocationView",
]
