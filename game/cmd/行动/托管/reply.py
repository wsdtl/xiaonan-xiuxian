"""托管命令回复构造。"""

from __future__ import annotations

from ...actions import CommandAction
from ...presentation import error_document

from datetime import datetime

from typing import Sequence

from game.features.tuoguan import HostingCopy, HostingResult
from message import DocumentMessage, M

_MODE_KEYS = {"personal": "独行", "team": "队伍", "sect": "宗门"}
_PHASE_KEYS = {
    "待开始": "等待开始",
    "待结束": "等待结束",
    "执行开始": "执行开始",
    "执行结束": "执行结束",
}
_ERROR_KEYS = {
    "member_cannot_start": "不是领队",
    "member_cannot_cancel": "跟随者不能取消",
    "member_cannot_resume": "不是领队恢复",
    "already_hosting": "已经托管",
    "not_hosting": "尚未托管",
    "not_paused": "无需恢复",
    "participant_busy": "参与者忙碌",
    "fellowship_conflict": "同行冲突",
    "group_changed": "同行变化",
    "state_incomplete": "同行变化",
    "session_invalid": "同行变化",
    "transaction_invalid": "同行变化",
    "request_conflict": "执行冲突",
    "cancel_conflict": "取消冲突",
    "unknown_activity": "活动未知",
    "too_few_activities": "活动过少",
    "too_many_activities": "活动过多",
}


def result(copy: HostingCopy, value: HostingResult) -> DocumentMessage:
    session = value.session
    document = M.document()
    if session is None or (value.action == "查看" and not value.active):
        command_one = _display_text(copy, "结果", "命令一")
        command_two = _display_text(copy, "结果", "命令二")
        return (
            document.section(
                _display_text(copy, "结果", "标题"),
                icon=_display_text(copy, "图标", "状态"),
            )
            .line(
                M.status("未托管", tone="muted"),
                " ",
                _display_text(copy, "结果", "无当前托管"),
            )
            .closing(
                M.command(command_one, command_one),
                "  或  ",
                M.command(command_two, command_two),
            )
            .build()
        )
    mode_key = _MODE_KEYS[session.mode]
    # 状态不放在 inline_section 里（那里走 _rich，塞不进按钮）：挪到独立一行，做成**分支按钮**。
    label = (
        _display_text(copy, "结果", "最近托管")
        if value.action == "查看" and not value.active
        else _display_text(copy, "结果", value.action)
    )
    document.section(
        _display_text(copy, "结果", "标题"), icon=_display_text(copy, "图标", "结果")
    ).line(M.command(label, "继续托管|取消托管") if value.active else M.text(label))
    document.section(
        _display_text(copy, "结果", mode_key), icon=_display_text(copy, "图标", "状态")
    )
    document.field(
        _display_text(copy, "结果", "人数"), len(session.participant_user_ids)
    )
    document.field(_display_text(copy, "结果", "计划"), " → ".join(session.activities))
    if len(session.activities) > 1 and session.status not in {"已取消", "已到期"}:
        next_index = (session.current_index + 1) % len(session.activities)
        document.field("下一活动", session.activities[next_index])
    activity_label = (
        "最后活动"
        if session.status in {"已取消", "已到期"}
        else _display_text(copy, "结果", "当前活动")
    )
    document.field(activity_label, session.current_activity)
    if session.status in {"已取消", "已到期"}:
        document.field(
            _display_text(copy, "结果", "当前阶段"),
            M.status(session.status, tone=_status_tone(session.status)),
        )
    else:
        phase_key = _PHASE_KEYS.get(session.phase, "等待开始")
        document.field(
            _display_text(copy, "结果", "当前阶段"),
            M.status(
                f"{session .status } · {_display_text (copy ,'结果',phase_key )}",
                tone=_status_tone(session.status),
            ),
        )
    if session.next_trigger_at is not None:
        document.field(
            _display_text(copy, "结果", "下次触发"), _time(session.next_trigger_at)
        )
    if session.expires_at is not None:
        document.field(
            _display_text(copy, "结果", "到期时间"), _time(session.expires_at)
        )
    document.field(
        _display_text(copy, "结果", "完成循环"),
        f"{session .cycle_count }{_display_text (copy ,'结果','循环单位')}",
    )
    document.field("已执行步骤", session.execution_count)
    if session.last_error:
        # 暂停状态那一段做成**一枚分支按钮**：点一下回「继续托管／取消托管」二选一菜单，只填入。
        document.section(_display_text(copy, "结果", "暂停原因")).line(
            M.command("继续托管", "继续托管|取消托管"), " ", session.last_error
        )
    return document.build()


def error(
    copy: HostingCopy, code: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    # 统一走 error_document：无 ` / ` 的文案渲染结果与原来相同。
    return error_document(
        _display_text(copy, "结果", "标题"),
        _display_text(copy, "图标", "结果"),
        "托管失败",
        _display_text(copy, "错误", _ERROR_KEYS.get(code, "同行变化")),
        tone="danger",
        actions=actions,
    )


def format_error(
    copy: HostingCopy, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    return error(copy, "format", actions)


def _time(value: datetime) -> str:
    return value.astimezone().strftime("%m-%d %H:%M")


def _status_tone(value: str) -> str:
    if value in {"已取消", "已到期", "已暂停"}:
        return "warning"
    if value in {"执行中", "托管中", "正常"}:
        return "positive"
    return "info"


def _display_text(copy: HostingCopy, section: str, key: str) -> str:
    return copy.text[section][key]


__all__ = ["error", "format_error", "result"]
