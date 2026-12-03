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
from plugins.xiuxian.game.failure import Failure


class TravelError(RuntimeError):
    """即时行路无法完成。"""


TravelQueryReason = WorldQueryReason | Literal[
    "坐标格式错误", "目的地格式错误", "未建档", "特殊空间", "查询异常"
]


class TravelQueryError(TravelError, ValueError, Failure):
    """行路拒绝原因和可供展示的地图查询数据。"""

    def __init__(
        self, reason: TravelQueryReason, *, world_query: WorldQueryError | None = None
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.world_query = world_query

    def text(self) -> str:
        query = self.world_query
        match self.reason:
            case "地点不存在":
                return f"地点不存在:{query.name if query else ''}"
            case "坐标越界":
                return f"坐标超出世界边界:{query.xy if query and query.xy else ''}"
            case "路线不可达":
                origin = query.origin_xy if query and query.origin_xy else ""
                destination = query.xy if query and query.xy else ""
                return f"从{origin}到{destination}没有可达路线."
            case "已在目的地":
                return "你已经身在此处,无须再次动身."
            case "坐标格式错误":
                return "坐标必须写成两个整数,例如[去 45 62]."
            case "目的地格式错误":
                return "目的地只能写地点名或一组坐标."
            case "未建档":
                return "请先创建人物."
            case "特殊空间":
                return "当前身处特殊空间,不能直接行路."
            case _:
                return "暂时无法查询行路,请稍后再试."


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
