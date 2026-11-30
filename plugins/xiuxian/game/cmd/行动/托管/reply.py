"""托管计划状态与错误原因投影。"""

from datetime import datetime

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.tuoguan import HostingResult


def _local_time(value: datetime | None) -> str | None:
    return value.astimezone().strftime("%m-%d %H:%M") if value is not None else None


def result_values(value: HostingResult, game_user_id: str) -> dict[str, object]:
    session = value.session
    if session is None or value.action == "查看" and not value.active:
        return {"有计划": False}
    terminal = session.status in {"已取消", "已到期"}
    can_manage = value.active and game_user_id == session.leader_user_id
    error = session.last_error
    return {
        "有计划": True,
        "可继续": can_manage and session.status == "已暂停",
        "可取消": can_manage,
        "仅本人": session.mode == "personal",
        "队伍": session.mode == "team",
        "宗门同行": session.mode == "sect",
        "人数": len(session.participant_user_ids),
        "计划": [markdown_literal(name) for name in session.activities],
        "剩余活动": [
            {"名称": markdown_literal(name), "数量": count}
            for name, count in session.remaining_activities.items()
            if count > 0 and len(session.activities) > 1 and not terminal
        ],
        "已结束": terminal,
        "活动": markdown_literal(session.previous_activity if terminal and session.previous_activity else session.current_activity),
        "状态": markdown_literal(session.status),
        **{phase: session.phase == phase for phase in ("待开始", "待结束", "执行开始", "执行结束")},
        "下次触发": _local_time(session.next_trigger_at),
        "到期时间": _local_time(session.expires_at),
        "完成循环": session.cycle_count,
        "执行步骤": session.execution_count,
        "暂停原因": {
            "命令不可用": error == "command_unavailable",
            "步骤未完成": error == "step_incomplete",
            "说明": markdown_literal(error) if error not in {"command_unavailable", "step_incomplete"} else "",
        } if error else None,
    }


def error_values(error: object, *, activity_limit: int | None = None) -> dict[str, object]:
    from plugins.xiuxian.game.features.tuoguan.failures import HostingFailure, HostingUnknown

    failure = error if isinstance(error, HostingFailure) else HostingUnknown()
    return {"原因": failure.text()}
