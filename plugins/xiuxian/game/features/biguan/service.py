"""闭关参与者解析与结算编排。"""

from __future__ import annotations

from datetime import datetime

from plugins.xiuxian.game.core.action_group import ActionGroupError, ActionGroupService
from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.data import JsonDataService, resource_definitions
from plugins.xiuxian.game.core.database import DatabaseError
from plugins.xiuxian.game.core.location import LocationError
from plugins.xiuxian.game.core.player_state import PlayerStateError
from plugins.xiuxian.game.core.retreat import (
    RetreatConflictError,
    RetreatError,
    RetreatInactiveError,
    RetreatLeaderRequiredError,
    RetreatProgress,
    RetreatService,
    RetreatSettlement,
    RetreatStartCommand,
    RetreatStarted,
)
from plugins.xiuxian.game.core.auto_travel import AutoTravelError, AutoTravelService
from plugins.xiuxian.game.features.character_panel import ResourcePanel, load_resource_panel
from ...core.service_base import InitializedService

from .failures import (
    ActivityConflict, AlreadyArrived, FellowsBusy, FellowsChanged, LeaderExits, LeaderStarts, NotRetreating, RetreatUnknown, TravelUnavailable,
)
from .contracts import (
    RetreatEntry,
    RetreatFeatureError,
)


class RetreatFeature(InitializedService):
    def __init__(
        self,
        data: JsonDataService,
        retreat: RetreatService,
        asset: AssetService,
        action_group: ActionGroupService,
        auto_travel: AutoTravelService,
    ) -> None:
        super().__init__(
            "闭关玩法尚未初始化",
            "闭关玩法已经初始化",
        )
        self._data = data
        self._retreat = retreat
        self._asset = asset
        self._action_group = action_group
        self._auto_travel = auto_travel

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._retreat.status().initialized:
            raise RuntimeError("闭关核心必须先于闭关玩法启动")
        if not self._action_group.status().initialized:
            raise RuntimeError("行动编排核心必须先于闭关玩法启动")
        self._action_group.require_common_action("闭关", "闭关玩法")
        self._initialized = True

    def resources(self) -> ResourcePanel:
        """结算页资源表：集合、展示顺序与上限属性都来自 战斗/定义/资源.json。"""

        return load_resource_panel(resource_definitions(self._data))

    def active_rounds(self) -> int:
        """主动单位数：闭关 5 分钟 = 1 个单位，不再显示整场 10 个单位。"""

        status = self._retreat.status()
        return max(1, status.active_seconds // status.unit_seconds)

    def active_remaining_seconds(self, remaining_seconds: int) -> int:
        status = self._retreat.status()
        return max(0, remaining_seconds - (status.maximum_seconds - status.active_seconds))

    async def start(self, game_user_id: str, request_id: str) -> RetreatStarted:
        moved_to = ""
        try:
            replay = await self._retreat.committed_start(game_user_id, request_id)
            if replay is not None:
                return replay
            moved_to = await self._auto_travel.ensure_at_function(
                game_user_id, "闭关", request_id, "空闲或托管"
            )
            group = await self._action_group.resolve(game_user_id)
            guards = await self._action_group.plan_guard(group, "空闲或托管")
            participants = group.participant_user_ids
            return await self._retreat.start(
                RetreatStartCommand(
                    game_user_id,
                    request_id,
                    participants,
                    active_seconds=self._retreat.status().active_seconds,
                ),
                guard_operations=guards,
            )
        except ActionGroupError as exc:
            raise _retreat_failure(exc.code, moved_to) from exc
        except AutoTravelError as exc:
            raise TravelUnavailable() from exc
        except (RetreatError, DatabaseError, LocationError, PlayerStateError) as exc:
            raise _feature_error(exc, location=moved_to) from exc

    async def enter_bare(self, game_user_id: str, request_id: str) -> RetreatEntry:
        """闭关：空闲开始，进行中看进度，已出关再开一轮。"""

        try:
            result = await self.progress(game_user_id)
        except RetreatFeatureError as exc:
            if not isinstance(exc, NotRetreating):
                raise
        else:
            if not result.settled or result.can_end:
                return RetreatEntry("progress", progress=result)
        return RetreatEntry("started", started=await self.start(game_user_id, request_id))

    async def progress_or_replay(self, game_user_id: str, request_id: str) -> RetreatEntry:
        """只读当前进度，活动已结束时允许回放原开始回执。"""
        try:
            progress = await self.progress(game_user_id)
        except RetreatFeatureError as exc:
            if not isinstance(exc, NotRetreating):
                raise
            try:
                replay = await self._retreat.committed_start(game_user_id, request_id)
            except (RetreatError, DatabaseError) as replay_error:
                raise _feature_error(replay_error) from replay_error
            if replay is None:
                raise
            return RetreatEntry("started", started=replay)
        return RetreatEntry("progress", progress=progress)

    async def exit(self, game_user_id: str, request_id: str) -> RetreatEntry:
        """出关：只结算当前进行中的闭关；旧总结不重放。"""

        return RetreatEntry(
            "settlement",
            settlement=await self.settle(game_user_id, request_id),
        )

    async def progress(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> RetreatProgress:
        try:
            return await self._retreat.progress(game_user_id, now=now)
        except (RetreatError, DatabaseError, PlayerStateError) as exc:
            raise _feature_error(exc) from exc

    async def settle(
        self,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
        expected_session_id: str | None = None,
    ) -> RetreatSettlement:
        try:
            return await self._retreat.settle(
                game_user_id,
                request_id,
                now=now,
                expected_session_id=expected_session_id,
            )
        except (RetreatError, DatabaseError, PlayerStateError) as exc:
            raise _feature_error(exc) from exc

    def cultivation_names(
        self, content_id: str, grade_id: str, category: str,
    ) -> tuple[str, str]:
        return str(self._data.entity(category, content_id)["名称"]), self._asset.grade(grade_id).name


def _feature_error(exc: Exception, *, location: str = "") -> RetreatFeatureError:
    if isinstance(exc, RetreatInactiveError):
        code = "no_active"
    elif isinstance(exc, RetreatLeaderRequiredError):
        code = "leader_required"
    elif isinstance(exc, RetreatConflictError):
        code = "conflict"
    else:
        code = "unavailable"
    return _retreat_failure(code, location)


__all__ = ["RetreatFeature"]


def _retreat_failure(code: str, location: str = ""):
    if code == "already_arrived":
        return AlreadyArrived(location)
    if code in {"no_retreat", "no_active"}:
        return NotRetreating()
    if code == "leader_required":
        return LeaderExits()
    if code == "member_cannot_start":
        return LeaderStarts()
    if code == "member_busy":
        return FellowsBusy()
    if code in {"fellowship_conflict", "group_changed"}:
        return FellowsChanged()
    if code == "travel_unavailable":
        return TravelUnavailable()
    if code == "conflict":
        return ActivityConflict()
    return RetreatUnknown()
