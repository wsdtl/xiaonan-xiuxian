"""用本地驱动器按托管计划触发正式游戏命令。"""

from __future__ import annotations

from plugins.xiuxian.game.features.tuoguan import HostingSession

import asyncio
from datetime import datetime, timedelta, timezone

from plugins.xiuxian.game.app import current_game_services
from launch import OnEvent, Scheduler, logger
from launch.adapter import dispatch_local_message

from .planner import LeaderPlanInputs, RESOURCE_NAMES, plan_batch

JOB_PREFIX = "hosting-plan-"
_running_plans: set[str] = set()
#: 长期伤势堆叠到上限（3 层）视为重伤，优先闭关。
HEAVY_INJURY_STACKS = 3


@OnEvent.connect(priority=200)
async def restore_hosting_jobs() -> None:
    """热重启后只恢复当前步骤，不追赶停机期间错过的循环。"""

    for session in await current_game_services().features.tuoguan.active_plans():
        schedule_plan(await plan_next_batch(session))


@Scheduler.job("interval", seconds=60, id="hosting_watchdog")
async def hosting_watchdog() -> None:
    """兜底巡检：调度器丢作业时，仍能把到期的托管计划推进一步。"""

    try:
        hosting = current_game_services().features.tuoguan
        for session in await hosting.active_plans():
            if session.status == "运行中":
                await plan_next_batch(session)
                await run_hosting_plan(session.session_id)
    except Exception:
        logger.exception("托管巡检失败")


def schedule_plan(session: HostingSession) -> None:
    if (
        session.status != "运行中"
        or session.next_trigger_at is None
        or not Scheduler.instance.running
    ):
        return
    current = datetime.now(timezone.utc)
    run_date = max(session.next_trigger_at, current + timedelta(milliseconds=50))
    Scheduler.instance.add_job(
        run_hosting_plan,
        "date",
        run_date=run_date,
        args=(session.session_id,),
        id=f"{JOB_PREFIX }{session .session_id }",
        replace_existing=True,
        misfire_grace_time=86400,
    )


async def schedule_active_plan(session: HostingSession) -> None:
    """启动与恢复请求可能回放历史回执，调度使用当前存档里的计划。"""
    hosting = current_game_services().core.hosting
    current = await hosting.current(session.leader_user_id)
    if current is None or current.session_id != session.session_id:
        return
    await plan_next_batch(current)
    current = await hosting.current(session.leader_user_id)
    if current is not None and current.session_id == session.session_id:
        schedule_plan(current)


def cancel_plan(session_id: str) -> None:
    job_id = f"{JOB_PREFIX }{str (session_id or '').strip ()}"
    if not Scheduler.instance.running:
        return
    job = Scheduler.instance.get_job(job_id)
    if job is not None:
        job.remove()


async def plan_next_batch(
    session: HostingSession, *, now: datetime | None = None
) -> HostingSession:
    """按领队当前状态规划下一批；已有覆盖或未到规划阶段时原样返回。"""

    if (
        session.status != "运行中"
        or session.phase != "待开始"
        or (session.batch_activity and session.batch_units > 0)
    ):
        return session
    try:
        services = current_game_services()
        hosting = services.core.hosting
        current = now or datetime.now(timezone.utc)
        if session.expires_at is not None and current >= session.expires_at:
            return session
        remaining_seconds = (
            int((session.expires_at - current).total_seconds())
            if session.expires_at is not None
            else hosting.status().maximum_seconds
        )
        inputs = await _leader_plan_inputs(session.leader_user_id)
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
    leader_user_id: str,
) -> LeaderPlanInputs:
    """读取领队资源比例、重伤标记与恢复丹数量；取不到时退化为资源充足。"""

    services = current_game_services()
    try:
        profile = await services.core.character.profile(leader_user_id)
        caps = services.features.tuoguan.resource_caps()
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
        injury = await services.core.injury.state(
            leader_user_id, services.features.tuoguan.player_subject
        )
        heavy_injury = any(
            entry.stacks >= HEAVY_INJURY_STACKS for entry in injury.entries
        )
    except Exception:  # noqa: BLE001 - 伤势取不到按无重伤
        logger.exception("托管读取领队伤势失败,按无重伤规划")
        heavy_injury = False
    try:
        stacks = await services.core.medicine.recovery_stacks(leader_user_id)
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


async def run_hosting_plan(session_id: str) -> None:
    """结束一批后先规划再开始下一批，每次唤醒最多分发两条命令。"""

    # 定时作业与巡检共享派发入口，已认领的步骤可以在下次唤醒时重试。
    if session_id in _running_plans:
        return
    _running_plans.add(session_id)
    try:
        hosting = current_game_services().features.tuoguan
        current_session = None
        for _ in range(2):
            execution = await hosting.claim_execution(session_id)
            if execution is None:
                return
            result = await dispatch_local_message(
                game_user_id=execution.leader_user_id,
                raw_message=execution.command,
                event_id=execution.request_id,
            )
            success = result.matched and await hosting.verify_execution(execution)
            error = ""
            if not success:
                error = "step_incomplete" if result.matched else "command_unavailable"
                logger.warning("托管步骤暂停，计划={}，命令={}，原因={}", session_id, execution.command, error)
            current_session = await hosting.complete_execution(
                execution,
                success=success,
                error=error,
            )
            if current_session is None or current_session.status != "运行中":
                return
            if execution.phase == "执行开始":
                schedule_plan(current_session)
                return
            current_session = await plan_next_batch(current_session)
        if current_session is not None:
            schedule_plan(current_session)
    except asyncio.CancelledError:
        # 热重启会取消正在唤醒的作业；计划仍在数据库中，启动后会重新恢复。
        return
    finally:
        _running_plans.remove(session_id)


async def settle_before_cancel(game_user_id: str, request_id: str) -> None:
    """取消前让当前已开始的活动按实际 elapsed 结算；失败只记日志，不阻塞取消。"""

    try:
        normalized = str(game_user_id or "").strip()
        services = current_game_services()
        if await services.core.database.committed_transaction(normalized, request_id):
            return
        session = await services.core.hosting.current(normalized)
        if session is None or session.leader_user_id != normalized:
            return
        execution = await services.core.hosting.claim_cancel_settlement(
            session.session_id
        )
        if execution is None:
            return
        result = await dispatch_local_message(
            game_user_id=execution.leader_user_id,
            raw_message=execution.command,
            event_id=execution.request_id,
        )
        if not result.matched:
            logger.warning("托管取消前结算命令未匹配: {}", execution.command)
    except Exception:  # noqa: BLE001 - 结算失败不能阻止取消
        logger.exception("托管取消前结算失败")


__all__ = [
    "cancel_plan",
    "plan_next_batch",
    "run_hosting_plan",
    "schedule_active_plan",
    "schedule_plan",
    "settle_before_cancel",
]
