"""宗门命令回复构造。"""

from __future__ import annotations

from typing import Sequence

from game.features.zongmen import SectAction, SectCopy, SectOperationResult, SectPage
from message import DocumentMessage, M

from ...actions import CommandAction, message_actions
from ...presentation import error_document

_ERROR_KEYS = {
    "name_invalid": "名称无效",
    "name_occupied": "名称占用",
    "entrance_occupied": "入口占用",
    "already_member": "已经加入",
    "not_member": "未加入",
    "not_leader": "不是宗主",
    "not_officer": "不是宗门执掌者",
    "leader_cannot_leave": "宗主不能退出",
    "target_missing": "缺少目标",
    "target_not_found": "目标不存在",
    "target_ambiguous": "目标不唯一",
    "cannot_invite_self": "不能邀请自己",
    "not_same_location": "不在同处",
    "not_surface": "不在地表",
    "not_at_park": "不在园区",
    "not_in_cave": "不在洞天",
    "target_busy": "目标忙碌",
    "target_already_member": "目标已经加入",
    "pending_invitation_exists": "已有邀请",
    "invitation_missing": "没有邀请",
    "invitation_expired": "邀请失效",
    "target_not_member": "目标不是成员",
    "cannot_remove_leader": "不能操作宗主",
    "elder_must_be_removed_first": "须先罢免长老",
    "target_not_disciple": "目标不是弟子",
    "target_not_elder": "目标不是长老",
    "cannot_transfer_self": "不能转让自己",
    "sect_changed": "宗门变化",
    "storage_not_empty": "宗藏非空",
}


def page(
    copy: SectCopy,
    value: SectPage,
    actions: tuple[SectAction, ...],
    *,
    notice: str = "",
    heading: str = "",
    merge_unjoined: bool = False,
) -> DocumentMessage:
    builder = M.document()
    section = None
    if heading:
        section = builder.section(heading, icon=_display_text(copy, "图标", "宗门"))
        if notice:
            section.line(notice)
    elif notice:
        builder.inline_section(
            _display_text(copy, "查看", "状态"),
            (
                M.status(_display_text(copy, "查看", "状态完成"), tone="positive"),
                *M.text(f" {notice }"),
            ),
            icon=_display_text(copy, "图标", "结果"),
        )
    if value.page == "未加入":
        if section is not None and merge_unjoined:
            section.line(_display_text(copy, "查看", "未加入"))
        else:
            builder.section(
                _display_text(copy, "查看", "状态"),
                icon=_display_text(copy, "图标", "宗门"),
                # 徽章「未加入」与文案「当前尚未加入宗门。」是同一件事；这句文案更长、
                # 信息更多，留文案去徽章。
            ).line(_display_text(copy, "查看", "未加入"))
    elif value.page == "待处理邀请":
        builder.section(
            _display_text(copy, "查看", "待处理邀请"),
            icon=_display_text(copy, "图标", "邀请"),
        ).line(
            M.status(_display_text(copy, "查看", "状态待处理"), tone="warning"),
            " ",
            _display_text(copy, "格式", "邀请来源").format_map(
                {"姓名": value.invitation_inviter_name, "宗门": value.invitation_name}
            ),
        ).small(
            _display_text(copy, "格式", "邀请时限").format_map(
                {"分钟": value.invitation_minutes}
            )
        )
    else:
        builder.section(
            _display_text(copy, "查看", "园区"),
            icon=_display_text(copy, "图标", "宗门"),
        ).field(_display_text(copy, "查看", "入口"), value.entrance).field(
            _display_text(copy, "查看", "园区"), _display_text(copy, "格式", "园区")
        )
        builder.section(
            _display_text(copy, "查看", "成员"),
            icon=_display_text(copy, "图标", "成员"),
        )
        leader_role = _display_text(copy, "查看", "角色宗主")
        for role in (
            leader_role,
            _display_text(copy, "查看", "角色长老"),
            _display_text(copy, "查看", "角色弟子"),
        ):
            names = tuple(
                member.name for member in value.members if member.role == role
            )
            if names:
                label = role if role == leader_role else f"{role }（{len (names )}）"
                content = M.text(label + "：")
                for index, name in enumerate(names):
                    if index:
                        content += M.text("、")
                    content += (M.command(name, f"查看 {name }"),)
                builder.line(content)
        builder.section(_display_text(copy, "查看", "进境"), icon="game.seed").row(
            (
                _display_text(copy, "查看", "等级"),
                M.progress(
                    value.sect_level,
                    value.maximum_sect_level,
                    tone="cultivation",
                    display="value",
                ),
            ),
            (
                _display_text(copy, "查看", "总贡献"),
                M.text(value.total_contribution, tone="cultivation"),
            ),
        )
        if value.remaining_contribution is not None:
            builder.field(
                _display_text(copy, "查看", "距下级"),
                str(value.remaining_contribution),
            )
            # 两个倍率都是 ×1 就是「没有任何加成」，印出来等于占一行什么都没说。
        if value.production_multiplier != 1 or value.facility_cost_multiplier != 1:
            builder.row(
                (
                    _display_text(copy, "查看", "资源增益"),
                    f"生产/采集 ×{value .production_multiplier :g}",
                ),
                (
                    _display_text(copy, "查看", "炼制消耗"),
                    f"灵石 ×{value .facility_cost_multiplier :g}",
                ),
            )
        builder.closing(_display_text(copy, "查看", "炼制贡献"))
    return builder.actions(message_actions(actions)).build()


def operation(
    copy: SectCopy, value: SectOperationResult, actions: tuple[SectAction, ...]
) -> DocumentMessage:
    notice = _display_text(copy, "结果", value.action).format_map(
        {"姓名": value.target_name}
    )
    if value.action == "创建":
        return page(copy, value.page, actions, notice=notice, heading="宗门创建: 完成")
    if value.action == "解散":
        return page(
            copy, value.page, actions, heading="宗门解散: 成功", merge_unjoined=True
        )
    return page(copy, value.page, actions, notice=notice)


def error(copy: SectCopy, code: str) -> DocumentMessage:
    # 统一走 error_document：无 ` / ` 的文案渲染结果与原来相同。
    return error_document(
        _display_text(copy, "查看", "标题"),
        _display_text(copy, "图标", "结果"),
        _display_text(copy, "错误", "操作失败"),
        _display_text(copy, "错误", _ERROR_KEYS.get(code, "宗门变化")),
        tone="danger",
    )


def format_error(copy: SectCopy, actions: Sequence[CommandAction]) -> DocumentMessage:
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


def _display_text(copy: SectCopy, section: str, key: str) -> str:
    return copy.text[section][key]


__all__ = ["error", "format_error", "operation", "page"]
