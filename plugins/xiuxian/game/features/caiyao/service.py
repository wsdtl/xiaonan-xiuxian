"""采药与采矿共用的参与者解析和结算编排。"""

from __future__ import annotations

from datetime import datetime, timedelta

from plugins.xiuxian.game.core.action_group import ActionGroupError, ActionGroupService
from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.core.database import DatabaseError, DatabaseMutation
from plugins.xiuxian.game.core.gathering import (
    GatheringConflictError,
    GatheringError,
    GatheringInactiveError,
    GatheringLeaderRequiredError,
    GatheringProgress,
    GatheringService,
    GatheringSettlement,
    GatheringStartCommand,
    GatheringStarted,
)
from plugins.xiuxian.game.core.location import LocationError
from plugins.xiuxian.game.core.player_state import PlayerStateError

from .contracts import GatheringEntry, GatheringFeatureError, HerbGatheringFeatureError
from .failures import (
    ActivityConflict, FellowsAway, FellowsBusy, FellowsChanged, GatheringUnknown, HostingControls, LeaderSettles, LeaderStarts, NoResource, NotGathering, SpecialSpace,
)

KIND = "采药"



class GatheringFeature:
    """采集活动链路：开始、看进度、结算；按绑定区分采药与采矿。"""

    def __init__(
        self,
        kind: str,
        error_cls: type[GatheringFeatureError],
        data: JsonDataService,
        gathering: GatheringService,
        asset: AssetService,
        action_group: ActionGroupService,
    ) -> None:
        self.kind = kind
        self._error_cls = error_cls
        self._data = data
        self._gathering = gathering
        self._asset = asset
        self._action_group = action_group
        self._initialized = False

    def initialize(self) -> None:
        kind = self.kind
        if self._initialized:
            raise RuntimeError(f"{kind}玩法已经初始化")
        self._gathering.mode_status(kind)
        if not self._action_group.status().initialized:
            raise RuntimeError(f"行动编排核心必须先于{kind}玩法启动")
        self._action_group.require_common_action(kind, f"{kind}玩法")
        self._initialized = True

    async def start(
        self, game_user_id: str, request_id: str, *,
        use_pity: bool = True,
        execution_guard: tuple[int, DatabaseMutation] | None = None,
    ) -> GatheringStarted:
        kind = self.kind
        try:
            replay = await self._gathering.committed_start(kind, game_user_id, request_id)
            if replay is not None:
                return replay
            if not use_pity and execution_guard is None:
                raise HostingControls(self.kind)
            group = await self._action_group.resolve(game_user_id)
            guards = await self._action_group.plan_guard(group, "空闲或托管且可行动")
            participants = group.participant_user_ids
            hosting_units = None
            if execution_guard is not None:
                hosting_units, version_check = execution_guard
                guards = (*guards, version_check)
            return await self._gathering.start(
                GatheringStartCommand(
                    kind, game_user_id, request_id, participants,
                    use_pity=use_pity, hosting_units=hosting_units,
                ),
                guard_operations=guards,
            )
        except ActionGroupError as exc:
            raise _gathering_failure(exc.code, self.kind) from exc
        except (GatheringError, DatabaseError, LocationError, PlayerStateError, ValueError) as exc:
            raise _gathering_failure(_failure_code(exc), self.kind) from exc

    async def enter_bare(
        self, game_user_id: str, request_id: str, *,
        use_pity: bool = True,
        execution_guard: tuple[int, DatabaseMutation] | None = None,
    ) -> GatheringEntry:
        """空闲开始，进行中看进度，已结束再开一轮。"""

        try:
            result = await self.progress(game_user_id)
        except GatheringFeatureError as exc:
            if not isinstance(exc, NotGathering):
                raise
        else:
            if not result.settled or result.can_end:
                return GatheringEntry("progress", progress=result)
        return GatheringEntry(
            "started",
            started=await self.start(
                game_user_id, request_id, use_pity=use_pity, execution_guard=execution_guard,
            ),
        )

    async def exit(self, game_user_id: str, request_id: str) -> GatheringEntry:
        """只结算当前进行中的会话。"""

        return GatheringEntry(
            "settlement", settlement=await self.settle(game_user_id, request_id)
        )

    async def progress(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> GatheringProgress:
        try:
            return await self._gathering.progress(self.kind, game_user_id, now=now)
        except (GatheringError, DatabaseError, PlayerStateError, ValueError) as exc:
            raise _gathering_failure(_failure_code(exc), self.kind) from exc

    async def settle(
        self,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
        expected_session_id: str | None = None,
    ) -> GatheringSettlement:
        try:
            return await self._gathering.settle(
                self.kind,
                game_user_id,
                request_id,
                now=now,
                expected_session_id=expected_session_id,
            )
        except (GatheringError, DatabaseError, PlayerStateError, ValueError) as exc:
            raise _gathering_failure(_failure_code(exc), self.kind) from exc

    def active_remaining_seconds(self, remaining_seconds: int) -> int:
        status = self._gathering.mode_status(self.kind)
        return max(0, remaining_seconds - (status.maximum_seconds - status.active_seconds))

    def active_ends_at(self, started: GatheringStarted) -> datetime:
        """主动短单位的结算时刻：开始时间 + 主动秒数。

        不能用整场结束时间（那是几百轮的托管时长）。旧会话没有主动秒数，
        退回整场结束时间，免得把一个还没走完的会话按 0 秒结算掉。
        """

        if started.active_seconds <= 0:
            return started.maximum_ends_at
        return started.started_at + timedelta(seconds=started.active_seconds)

    def item_names(self, item_id: str, grade_id: str) -> tuple[str, str]:
        return self._asset.inventory_names(item_id, grade_id)


def _failure_code(error: Exception) -> str:
    if isinstance(error, GatheringInactiveError):
        return "no_active"
    if isinstance(error, GatheringLeaderRequiredError):
        return "leader_required"
    if isinstance(error, GatheringConflictError):
        return error.code
    return "unavailable"


class HerbGatheringFeature(GatheringFeature):
    def __init__(
        self,
        data: JsonDataService,
        gathering: GatheringService,
        asset: AssetService,
        action_group: ActionGroupService,
    ) -> None:
        super().__init__(KIND, HerbGatheringFeatureError, data, gathering, asset, action_group)


__all__ = ["GatheringFeature", "HerbGatheringFeature", "KIND"]


def _gathering_failure(code: str, facility: str):
    if code == "no_active":
        return NotGathering(facility)
    if code == "leader_required":
        return LeaderSettles(facility)
    if code == "member_cannot_start":
        return LeaderStarts(facility)
    if code == "member_busy":
        return FellowsBusy(facility)
    if code in {"fellowship_conflict", "group_changed"}:
        return FellowsChanged(facility)
    if code == "hosting_required":
        return HostingControls(facility)
    if code == "separated":
        return FellowsAway(facility)
    if code == "special_space":
        return SpecialSpace(facility)
    if code == "no_pool":
        return NoResource(facility)
    if code == "conflict":
        return ActivityConflict(facility)
    return GatheringUnknown(facility)
