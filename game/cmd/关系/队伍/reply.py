"""队伍命令回复构造。"""

from __future__ import annotations

from collections.abc import Sequence

from game.features.duiwu import TeamAction, TeamCopy, TeamOperationResult, TeamPage
from message import DocumentMessage, M

from ...actions import CommandAction, message_actions
from ...presentation import error_document

_ERROR_KEYS = {
    "target_missing": "缺少目标",
    "target_not_found": "目标不存在",
    "target_ambiguous": "目标不唯一",
    "cannot_invite_self": "不能邀请自己",
    "cannot_reach_leader": "无法抵达队长",
    "target_busy": "目标忙碌",
    "actor_busy": "当前忙碌",
    "not_grouped": "未组队",
    "already_grouped": "已经组队",
    "target_grouped": "目标已经组队",
    "not_leader": "不是队长",
    "target_not_member": "目标不是成员",
    "cannot_remove_leader": "不能操作队长",
    "cannot_transfer_self": "不能移交自己",
    "team_full": "队伍已满",
    "pending_invitation_exists": "已有邀请",
    "invitation_missing": "没有邀请",
    "invitation_expired": "邀请失效",
    "team_changed": "队伍变化",
    "team_state_invalid": "队伍变化",
    "team_state_incomplete": "队伍变化",
    "team_role_inconsistent": "队伍变化",
    "team_snapshot_invalid": "队伍变化",
    "team_snapshot_overflow": "队伍变化",
    "member_cannot_start": "队员不能发起",
}


def _invitation_line(copy: TeamCopy, name: str) -> tuple:
    marker = "\u0000"
    text = _display_text(copy, "格式", "邀请来源").format_map({"姓名": marker})
    head, _, tail = text.partition(marker)
    return (M.text(head), M.command(name, f"查看 {name }"), M.text(tail))


def page(
    copy: TeamCopy,
    value: TeamPage,
    actions: tuple[TeamAction, ...],
    *,
    notice: str = "",
) -> DocumentMessage:
    builder = M.document()
    section = builder.section(
        _display_text(copy, "查看", "标题"), icon=_display_text(copy, "图标", "队伍")
    )
    if notice:
        section.line(M.status("完成", tone="positive"), " ", notice)
    if not value.members:
        section.line(
            M.status("独行", tone="muted"), " ", _display_text(copy, "查看", "未组队")
        )
    else:
        section.field(
            _display_text(copy, "查看", "人数"),
            _display_text(copy, "格式", "人数").format_map(
                {"当前": len(value.members), "上限": value.maximum_players}
            ),
        )
        if len(value.members) == 1:
            builder.line(_display_text(copy, "查看", "单人队伍"))
        builder.section(
            _display_text(copy, "查看", "成员"),
            icon=_display_text(copy, "图标", "成员"),
        )
        template = _display_text(copy, "格式", "成员")
        marker = "\u0000"
        for index, member in enumerate(value.members, start=1):
            text = template.format_map({"姓名": marker, "身份": member.role})
            head, _, tail = text.partition(marker)
            builder.item(
                index,
                M.text(head),
                M.command(member.name, f"查看 {member .name }"),
                M.text(tail),
            )
    if value.invitation is not None:
        builder.section(
            _display_text(copy, "查看", "待处理邀请"),
            icon=_display_text(copy, "图标", "邀请"),
        ).line(*_invitation_line(copy, value.invitation.inviter_name)).small(
            _display_text(copy, "格式", "邀请时限").format_map(
                {"分钟": value.invitation.remaining_minutes}
            )
        )
    return builder.actions(message_actions(actions)).build()


def operation(
    copy: TeamCopy,
    value: TeamOperationResult,
    actions: tuple[TeamAction, ...],
) -> DocumentMessage:
    notice = _display_text(copy, "结果", value.action).format_map(
        {"姓名": value.target_name}
    )
    return page(copy, value.page, actions, notice=notice)


def error(copy: TeamCopy, code: str) -> DocumentMessage:
    key = _ERROR_KEYS.get(code, "队伍变化")
    return error_document(
        _display_text(copy, "查看", "标题"),
        _display_text(copy, "图标", "邀请"),
        "操作失败",
        _display_text(copy, "错误", key),
    )


def format_error(copy: TeamCopy, actions: Sequence[CommandAction]) -> DocumentMessage:
    """格式错误：说清这次该写什么（按命令的用法），并给「查看帮助」按钮。"""

    return error_document(
        _display_text(copy, "查看", "标题"),
        _display_text(copy, "图标", "邀请"),
        "格式有误",
        _display_text(copy, "错误", "写法"),
        tone="warning",
        actions=actions,
        hint=_display_text(copy, "错误", "格式"),
    )


def _display_text(copy: TeamCopy, section: str, key: str) -> str:
    return copy.text[section][key]


__all__ = ["error", "format_error", "operation", "page"]
