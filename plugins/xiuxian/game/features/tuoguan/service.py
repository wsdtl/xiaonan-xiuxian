"""托管玩法的业务入口与展示编排。"""

from __future__ import annotations

from collections.abc import Mapping

from plugins.xiuxian.game.core.hosting import (
    HostingSession,
    HostingExecution,
    HostingError,
    HostingService,
)

from plugins.xiuxian.game.core.data import JsonDataService, resource_caps
from plugins.xiuxian.game.core.injury import PLAYER_KEY

from .contracts import HostingFeatureError, HostingResult
from .failures import (
    AlreadyHosting, CancelConflict, ExecutionConflict, FellowshipConflict, FellowsChanged, FollowerCannotCancel, HostingFailure, HostingUnknown, InvalidUnits, NotEnoughUnits, NotHosting, NotLeader, NotLeaderResume, NotPaused, ParticipantBusy, TooFewActivities, TooManyActivities, UnknownActivity,
)


class HostingFeature:
    def __init__(self, data: JsonDataService, hosting: HostingService) -> None:
        self._data = data
        self._hosting = hosting
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("托管玩法微服务已经初始化")
        if not self._hosting.status().initialized:
            raise RuntimeError("托管核心必须先于托管玩法启动")
        self._initialized = True

    def resource_caps(self) -> Mapping[str, str]:
        """托管规划使用的资源上限表：资源 → 上限属性。"""

        return resource_caps(self._data)

    @property
    def player_subject(self) -> str:
        """托管领队在长期伤势里的主体键；核心只读常量，命令层不再直接导入核心。"""

        return PLAYER_KEY

    async def start(
        self, game_user_id: str, request_id: str, activities: tuple[str, ...]
    ) -> HostingResult:
        try:
            session = await self._hosting.start(game_user_id, request_id, activities)
        except HostingError as exc:
            raise _hosting_failure(exc) from exc
        return HostingResult("开启", session)

    async def current(self, game_user_id: str) -> HostingResult:
        try:
            session = await self._hosting.current(game_user_id)
            if session is not None:
                return HostingResult("查看", session)
            latest = await self._hosting.latest(game_user_id)
        except HostingError as exc:
            raise _hosting_failure(exc) from exc
        return HostingResult("查看", latest, active=False)

    async def resume(self, game_user_id: str, request_id: str) -> HostingResult:
        try:
            session = await self._hosting.resume(game_user_id, request_id)
        except HostingError as exc:
            raise _hosting_failure(exc) from exc
        return HostingResult("继续", session)

    async def cancel(self, game_user_id: str, request_id: str) -> HostingResult:
        try:
            session = await self._hosting.cancel(game_user_id, request_id)
        except HostingError as exc:
            raise _hosting_failure(exc) from exc
        return HostingResult("取消", session, active=False)

    async def active_plans(self) -> tuple[HostingSession, ...]:
        return await self._hosting.active_plans()

    async def claim_execution(self, session_id: str) -> HostingExecution | None:
        return await self._hosting.claim_execution(session_id)

    async def verify_execution(self, execution: HostingExecution) -> bool:
        return await self._hosting.verify_execution(execution)

    async def complete_execution(
        self, execution: HostingExecution, *, success: bool, error: str = ""
    ) -> HostingSession | None:
        return await self._hosting.complete_execution(
            execution, success=success, error=error
        )


def _hosting_failure(error: HostingError) -> HostingFailure:
    code = error.code
    if code == "too_few_activities":
        return TooFewActivities(error.activity_limit or 0)
    if code == "too_many_activities":
        return TooManyActivities(error.activity_limit or 0)
    mapping = {
        "member_cannot_start": NotLeader,
        "member_cannot_cancel": FollowerCannotCancel,
        "member_cannot_resume": NotLeaderResume,
        "already_hosting": AlreadyHosting,
        "not_hosting": NotHosting,
        "not_paused": NotPaused,
        "participant_busy": ParticipantBusy,
        "fellowship_conflict": FellowshipConflict,
        "group_changed": FellowsChanged,
        "request_conflict": ExecutionConflict,
        "cancel_conflict": CancelConflict,
        "unknown_activity": UnknownActivity,
        "batch_units_invalid": InvalidUnits,
        "too_many_units": NotEnoughUnits,
    }
    return mapping.get(code, HostingUnknown)()


__all__ = ["HostingFeature"]
