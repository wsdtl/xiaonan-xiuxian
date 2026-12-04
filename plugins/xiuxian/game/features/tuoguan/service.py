"""托管玩法的业务入口与展示编排。"""

from __future__ import annotations

from datetime import datetime, timezone

from launch import logger
from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.database import DatabaseService, SharedEntityMutation
from plugins.xiuxian.game.core.injury import InjuryService, PLAYER_KEY
from plugins.xiuxian.game.core.medicine import MedicineService
from plugins.xiuxian.game.core.hosting import (
    HostingSession,
    HostingExecution,
    HostingError,
    HostingService,
)
from plugins.xiuxian.game.core.data import JsonDataService, resource_caps
from ...core.service_base import InitializedService

from .contracts import HostingResult
from .planner import RESOURCE_NAMES, LeaderPlanInputs, plan_batch
from .failures import (
    AlreadyHosting, CancelConflict, ExecutionConflict, FellowshipConflict, FellowsChanged, FollowerCannotCancel, HostingFailure, HostingUnknown, InvalidUnits, NotEnoughUnits, NotHosting, NotLeader, NotLeaderResume, NotPaused, ParticipantBusy, TooFewActivities, TooManyActivities, UnknownActivity,
)


HEAVY_INJURY_STACKS = 3


class HostingFeature(InitializedService):
    def __init__(
        self, data: JsonDataService, hosting: HostingService, database: DatabaseService,
        character: CharacterService, injury: InjuryService, medicine: MedicineService,
    ) -> None:
        super().__init__(
            "托管玩法微服务尚未初始化",
            "托管玩法微服务已经初始化",
        )
        self._data = data
        self._hosting = hosting
        self._database = database
        self._character = character
        self._injury = injury
        self._medicine = medicine

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._hosting.status().initialized:
            raise RuntimeError("托管核心必须先于托管玩法启动")
        self._initialized = True

    async def start(
        self, game_user_id: str, request_id: str, activities: tuple[str, ...]
    ) -> HostingResult:
        return await self._session(
            "开启", self._hosting.start(game_user_id, request_id, activities)
        )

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
        return await self._session(
            "继续", self._hosting.resume(game_user_id, request_id)
        )

    async def cancel(self, game_user_id: str, request_id: str) -> HostingResult:
        return await self._session(
            "取消", self._hosting.cancel(game_user_id, request_id), active=False
        )

    async def _session(self, label: str, call, *, active: bool = True) -> HostingResult:
        """三个托管操作共用的收尾：转调核心、换异常、包回执。"""

        try:
            session = await call
        except HostingError as exc:
            raise _hosting_failure(exc) from exc
        if active:
            return HostingResult(label, session)
        return HostingResult(label, session, active=False)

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

    async def active_for(self, game_user_id: str) -> HostingSession | None:
        return await self._hosting.current(game_user_id)

    async def authorize_execution(
        self, *, game_user_id: str, request_id: str, activity: str, phase: str
    ) -> bool:
        return await self._hosting.authorize_execution(
            game_user_id=game_user_id, request_id=request_id, activity=activity, phase=phase
        )

    async def plan_execution_guard(
        self, *, game_user_id: str, request_id: str, activity: str, phase: str
    ) -> tuple[int, SharedEntityMutation] | None:
        return await self._hosting.plan_execution_guard(
            game_user_id=game_user_id, request_id=request_id, activity=activity, phase=phase
        )

    async def claim_cancel_settlement(
        self, game_user_id: str, request_id: str
    ) -> HostingExecution | None:
        user = str(game_user_id or "").strip()
        if await self._database.committed_transaction(user, request_id):
            return None
        session = await self._hosting.current(user)
        if session is None or session.leader_user_id != user:
            return None
        return await self._hosting.claim_cancel_settlement(session.session_id)

    async def plan_next_batch(
        self, session: HostingSession, *, now: datetime | None = None
    ) -> HostingSession:
        """按领队当前状态规划下一批；已有覆盖或未到规划阶段时原样返回。"""

        if (
            session.status != "运行中"
            or session.phase != "待开始"
            or (session.batch_activity and session.batch_units > 0)
        ):
            return session
        try:
            hosting = self._hosting
            current = now or datetime.now(timezone.utc)
            if session.expires_at is not None and current >= session.expires_at:
                return session
            remaining_seconds = (
                int((session.expires_at - current).total_seconds())
                if session.expires_at is not None
                else hosting.status().maximum_seconds
            )
            inputs = await self._leader_plan_inputs(session.leader_user_id)
            status = hosting.status()
            planned = plan_batch(
                _remaining_activities(session),
                remaining_seconds,
                inputs.resources,
                heavy_injury=inputs.heavy_injury,
                recovery_pills=inputs.recovery_pills,
                previous_activity=session.previous_activity,
                maximum_units=status.maximum_batch_units,
                activity_seconds=status.activity_seconds,
            )
            if planned is None:
                return session
            activity, units, reason = planned.activity, planned.units, planned.reason
            logger.debug(
                "托管规划下一批: {} {} 个单位 ({})",
                activity,
                units,
                reason,
            )
            updated = await hosting.set_next_batch(
                session.session_id,
                activity,
                units,
                expected_execution_count=session.execution_count,
                now=current,
            )
            return updated or session
        except Exception:  # noqa: BLE001 - 规划失败不能挡住已有计划
            logger.exception("托管规划下一批失败")
            return session

    async def _leader_plan_inputs(
        self, leader_user_id: str,
    ) -> LeaderPlanInputs:
        """读取领队资源比例、重伤标记与恢复丹数量；取不到时退化为资源充足。"""

        try:
            profile = await self._character.profile(leader_user_id)
            caps = resource_caps(self._data)
            attributes = dict(profile.standing_attributes)
            current = dict(profile.resources)
            resources: dict[str, float] = {}
            for name in RESOURCE_NAMES:
                cap = _number(attributes.get(caps.get(name, ""), 0))
                amount = _number(current.get(name, 0))
                resources[name] = (
                    1.0 if cap <= 0 else min(1.0, max(0.0, amount / cap))
                )
        except Exception:  # noqa: BLE001 - 取不到就按资源充足
            logger.exception("托管读取领队资源失败,按资源充足规划")
            return LeaderPlanInputs({name: 1.0 for name in RESOURCE_NAMES}, False, None)
        try:
            injury = await self._injury.state(
                leader_user_id, PLAYER_KEY
            )
            heavy_injury = any(
                entry.stacks >= HEAVY_INJURY_STACKS for entry in injury.entries
            )
        except Exception:  # noqa: BLE001 - 伤势取不到按无重伤
            logger.exception("托管读取领队伤势失败,按无重伤规划")
            heavy_injury = False
        try:
            stacks = await self._medicine.recovery_stacks(leader_user_id)
            recovery_pills = sum(stack.quantity for stack in stacks)
        except Exception:  # noqa: BLE001 - 丹药取不到按有
            logger.exception("托管读取恢复丹失败,按有恢复丹规划")
            recovery_pills = None
        return LeaderPlanInputs(resources, heavy_injury, recovery_pills)


def _number(value: object) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _remaining_activities(session: HostingSession) -> dict[str, int]:
    if session.remaining_activities:
        return dict(session.remaining_activities)
    counts: dict[str, int] = {}
    for activity in session.activities:
        counts[activity] = counts.get(activity, 0) + 1
    return counts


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
