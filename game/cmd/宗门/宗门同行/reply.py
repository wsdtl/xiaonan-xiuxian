"""宗门同行命令回复构造。"""

from __future__ import annotations

from collections.abc import Sequence

from game.features.zongmen_tongxing import (
    SectFollowAction,
    SectFollowCopy,
    SectFollowPage,
    SectFollowResult,
)
from message import DocumentMessage, M

from ...actions import CommandAction, message_actions
from ...presentation import error_document

_ERROR_KEYS = {
    "not_member": "未加入宗门",
    "not_leader": "不是宗主",
    "follow_not_started": "尚未召集",
    "follow_full": "同行已满",
    "not_following": "尚未同行",
    "target_not_following": "目标不在同行",
    "target_missing": "缺少目标",
    "target_ambiguous": "目标不唯一",
    "follow_leader_cannot_leave": "宗主不能离开",
    "cannot_remove_leader": "不能请离宗主",
    "not_same_location": "不在同处",
    "actor_busy": "当前忙碌",
    "fellowship_conflict": "同行状态冲突",
    "sect_changed": "同行变化",
}


def page(
    copy: SectFollowCopy,
    value: SectFollowPage,
    actions: tuple[SectFollowAction, ...],
    *,
    notice: str = "",
) -> DocumentMessage:
    builder = M.document()
    if notice:
        builder.inline_section(
            _display_text(copy, "查看", "状态"),
            (
                M.status(_display_text(copy, "查看", "状态完成"), tone="positive"),
                *M.text(f" {notice }"),
            ),
            icon=_display_text(copy, "图标", "结果"),
        )
    builder.inline_section(
        _display_text(copy, "查看", "当前"),
        M.status(
            _display_text(copy, "查看", value.page),
            tone="positive" if value.members else "muted",
        ),
        icon=_display_text(copy, "图标", "同行"),
    )
    if value.members:
        leader = next(
            (
                member.name
                for member in value.members
                if member.role == _display_text(copy, "查看", "角色宗主")
            ),
            value.leader_name,
        )
        builder.section(
            _display_text(copy, "查看", "成员"),
            icon=_display_text(copy, "图标", "成员"),
        ).row(
            (
                _display_text(copy, "查看", "人数"),
                _display_text(copy, "格式", "人数").format_map(
                    {"当前": len(value.members), "上限": value.maximum_members}
                ),
            ),
            (
                _display_text(copy, "查看", "角色领队"),
                M.command(leader, f"查看 {leader }"),
            ),
        )
        names = tuple(member.name for member in value.members if member.name != leader)
        if names:
            content = M.text(
                f"{_display_text (copy ,'查看','同行标签')}（{len (names )}）："
            )
            for index, name in enumerate(names):
                if index:
                    content += M.text("、")
                content += (M.command(name, f"查看 {name }"),)
            builder.line(content)
    return builder.actions(message_actions(actions)).build()


def operation(
    copy: SectFollowCopy,
    value: SectFollowResult,
    actions: tuple[SectFollowAction, ...],
) -> DocumentMessage:
    notice = _display_text(copy, "结果", value.action).format_map(
        {"姓名": value.target_name}
    )
    return page(copy, value.page, actions, notice=notice)


def error(
    copy: SectFollowCopy, code: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    # 统一走 error_document：无 ` / ` 的文案渲染结果与原来相同。
    return error_document(
        _display_text(copy, "查看", "标题"),
        _display_text(copy, "图标", "结果"),
        _display_text(copy, "错误", "同行失败"),
        _display_text(copy, "错误", _ERROR_KEYS.get(code, "同行变化")),
        tone="danger",
        actions=actions,
        hint=_display_text(copy, "错误", "格式"),
    )


def format_error(
    copy: SectFollowCopy, actions: Sequence[CommandAction]
) -> DocumentMessage:
    """格式错误：说清这次该写什么（按命令的用法），并给「查看帮助」按钮。"""

    return error_document(
        _display_text(copy, "查看", "标题"),
        _display_text(copy, "图标", "结果"),
        _display_text(copy, "错误", "格式有误"),
        _display_text(copy, "错误", "写法"),
        tone="warning",
        actions=actions,
        hint=_display_text(copy, "错误", "格式"),
    )


def _display_text(copy: SectFollowCopy, section: str, key: str) -> str:
    return copy.text[section][key]


__all__ = ["error", "format_error", "operation", "page"]
