"""即时行路的世界规划与人物迁移编排。"""

from __future__ import annotations

from plugins.xiuxian.game.core.action_group import ActionGroupError, ActionGroupService
from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.location import (
    GroupLocationMoveCommand,
    LocationConflictError,
    LocationService,
)
from plugins.xiuxian.game.core.player_state import PlayerStateService
from ...core.service_base import InitializedService
from plugins.xiuxian.game.core.world import (
    JourneyQuery,
    LocationQuery,
    WorldQueryError,
    WorldService,
)

from .contracts import (
    TravelConflictError,
    TravelQueryError,
    TravelRequest,
    TravelResult,
)


class TravelFeature(InitializedService):
    """即时完成一次行程，不持有路线或人物状态。"""

    def __init__(
        self,
        world: WorldService,
        character: CharacterService,
        location: LocationService,
        action_group: ActionGroupService,
        player_state: PlayerStateService,
    ) -> None:
        super().__init__(
            "行路玩法微服务尚未初始化",
            "行路玩法微服务已经初始化",
        )
        self._world = world
        self._character = character
        self._location = location
        self._action_group = action_group
        self._player_state = player_state

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._world.status().initialized:
            raise RuntimeError("世界核心必须先于行路玩法启动")
        if not self._character.status().initialized:
            raise RuntimeError("角色核心必须先于行路玩法启动")
        if not self._location.status().initialized:
            raise RuntimeError("玩家位置核心必须先于行路玩法启动")
        if not self._action_group.status().initialized:
            raise RuntimeError("行动编排核心必须先于行路玩法启动")
        self._action_group.require_common_action("去", "行路玩法")
        if not self._player_state.status().initialized:
            raise RuntimeError("人物状态核心必须先于行路玩法启动")
        self._initialized = True

    async def travel(self, request: TravelRequest) -> TravelResult:
        if not self._initialized:
            raise RuntimeError("行路玩法微服务尚未初始化")
        destination = _destination_query(request.destination)
        public_profiles = await self._character.public_profiles((request.game_user_id,))
        if not public_profiles:
            raise TravelQueryError("未建档")
        character = public_profiles[0]
        try:
            replayed = await self._location.committed_move_many(request.game_user_id, request.request_id)
            if replayed is not None:
                if self._world.locate(destination).xy != replayed.destination_xy:
                    raise LocationConflictError("请求编号已经用于其他目的地")
                plan = self._world.plan_journey(JourneyQuery(
                    replayed.origin_xy, LocationQuery(xy=replayed.destination_xy), character.realm_id))
                return TravelResult(plan, replayed.participant_user_ids, True, self._world.altitude_unit)
            group = await self._action_group.resolve(request.game_user_id)
            participants = group.participant_user_ids
            checks = await self._action_group.plan_guard(group, "自主空闲或休息且可行动")
        except ActionGroupError as exc:
            raise TravelConflictError("同行身份或行动准入不允许本次行路") from exc
        except LocationConflictError as exc:
            raise TravelConflictError(str(exc)) from exc
        except WorldQueryError as exc:
            raise TravelQueryError(exc.reason, world_query=exc) from exc
        except ValueError as exc:
            raise TravelQueryError("查询异常") from exc
        current = await self._location.current(request.game_user_id)
        if current.space_type != "地表":
            raise TravelQueryError("特殊空间")
        try:
            plan = self._world.plan_journey(
                JourneyQuery(
                    origin_xy=current.xy,
                    destination=destination,
                    realm_id=character.realm_id,
                )
            )
        except WorldQueryError as exc:
            raise TravelQueryError(exc.reason, world_query=exc) from exc
        except ValueError as exc:
            raise TravelQueryError("查询异常") from exc
        try:
            moved = await self._location.move_many(
                GroupLocationMoveCommand(
                    owner_user_id=request.game_user_id,
                    request_id=request.request_id,
                    participant_user_ids=participants,
                    expected_origin_xy=current.xy,
                    destination_xy=plan.destination.xy,
                ),
                guard_operations=checks,
            )
        except LocationConflictError as exc:
            raise TravelConflictError(str(exc)) from exc
        if not moved.changed:
            raise TravelQueryError("已在目的地")
        return TravelResult(
            plan=plan,
            participant_user_ids=participants,
            replayed=moved.replayed,
            altitude_unit=self._world.altitude_unit,
        )


def _destination_query(value: object) -> LocationQuery:
    parts = str(value or "").split()
    if len(parts) == 1:
        return LocationQuery(location_name=parts[0])
    if len(parts) == 2:
        try:
            return LocationQuery(xy=(int(parts[0]), int(parts[1])))
        except ValueError as exc:
            raise TravelQueryError("坐标格式错误") from exc
    raise TravelQueryError("目的地格式错误")


__all__ = ["TravelFeature"]
