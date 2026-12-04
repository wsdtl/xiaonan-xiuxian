"""用本地驱动器按托管计划触发正式游戏命令。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from plugins.xiuxian.game.features.tuoguan import HostingSession
from plugins.xiuxian.game.app import current_game_services
from launch import OnEvent, Scheduler, logger
from launch.adapter import dispatch_local_message

JOB_PREFIX = "hosting-plan-"
_running_plans: set[str] = set()


@OnEvent.connect(priority=200)
async def restore_hosting_jobs() -> None:
    """热重启后只恢复当前步骤，不追赶停机期间错过的循环。"""

    hosting = current_game_services().features.tuoguan
    for session in await hosting.active_plans():
        schedule_plan(await hosting.plan_next_batch(session))


@Scheduler.job("interval", seconds=60, id="hosting_watchdog")
async def hosting_watchdog() -> None:
    """兜底巡检：调度器丢作业时，仍能把到期的托管计划推进一步。"""

    try:
        hosting = current_game_services().features.tuoguan
        for session in await hosting.active_plans():
            if session.status == "运行中":
                await hosting.plan_next_batch(session)
                await run_hosting_plan(session.session_id)
    except Exception:  # noqa: BLE001 - 巡检失败只记日志，下轮继续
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
        id=f"{JOB_PREFIX}{session.session_id}",
        replace_existing=True,
        misfire_grace_time=86400,
    )


async def schedule_active_plan(session: HostingSession) -> None:
    """启动与恢复请求可能回放历史回执，调度使用当前存档里的计划。"""
    hosting = current_game_services().features.tuoguan
    current = await hosting.active_for(session.leader_user_id)
    if current is None or current.session_id != session.session_id:
        return
    await hosting.plan_next_batch(current)
    current = await hosting.active_for(session.leader_user_id)
    if current is not None and current.session_id == session.session_id:
        schedule_plan(current)


def cancel_plan(session_id: str) -> None:
    job_id = f"{JOB_PREFIX}{str(session_id or '').strip()}"
    if not Scheduler.instance.running:
        return
    job = Scheduler.instance.get_job(job_id)
    if job is not None:
        job.remove()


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
            current_session = await hosting.plan_next_batch(current_session)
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
        hosting = current_game_services().features.tuoguan
        execution = await hosting.claim_cancel_settlement(game_user_id, request_id)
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
    "run_hosting_plan",
    "schedule_active_plan",
    "schedule_plan",
    "settle_before_cancel",
]
