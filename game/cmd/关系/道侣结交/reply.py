"""道侣结交命令回复构造。"""

from __future__ import annotations

from ...presentation import error_document

from collections.abc import Mapping

from decimal import Decimal

from typing import Sequence

from game.features.daolv_jiejiao import (
    CompanionConversation,
    CompanionCopy,
    CompanionFarewellResult,
    CompanionGiftResult,
    CompanionInvitationResult,
    CompanionRosterView,
    CompanionView,
)
from message import DocumentMessage, M

from ...actions import CommandAction, message_actions


def text(copy: CompanionCopy, section: str, key: str, values: Mapping[str, object] | None = None) -> str:
    return copy.text[section][key].format_map(values or {})


def error(
    copy: CompanionCopy, message: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    # 形状统一走 error_document（game/cmd/presentation.py），行为与原来一致。
    return error_document(        text(copy, "错误", "标题"), copy.icons["错误"], "交互失败", message, tone="danger",
        actions=actions,
        hint=text(copy, "命令", "格式"),
    )


def view(copy: CompanionCopy, value: CompanionView, actions: tuple[CommandAction, ...]) -> DocumentMessage:
    definition = value.definition
    relation_text = (
        text(copy, "查看", "尚未结交")
        if not value.has_relation
        else _affection(value.relation.current_affection)
    )
    return (
        M.document()

        .section(text(copy, "查看", "身份"), icon=copy.icons["身份"])
        .row(
            (text(copy, "查看", "称号"), definition.title),
            (text(copy, "查看", "性别"), definition.gender),
        )
        .row(
            (text(copy, "查看", "境界"), definition.realm_name),
            (text(copy, "查看", "等级"), definition.level),
        )
        .line(definition.description)
        .section(text(copy, "查看", "喜好"), icon=copy.icons["喜好"])
        .line(
            "、".join(
                name.removeprefix("灵植-") + "灵植"
                for name in definition.favorite_pool_names
            )
        )
        .small(definition.dialogue.preference)
        .section(text(copy, "查看", "关系"), icon=copy.icons["关系"])
        .field(
            text(copy, "查看", "当前好感"),
            M.progress(
                float(value.relation.current_affection),
                100,
                tone="companion",
                display="value",
            )
            if value.has_relation
            else M.status(relation_text, tone="muted"),
        )
        # 徽章已经写着「同行中 / 未同行」，后面再跟一句「正在与你同行 / 如今并未同行」
        # 就是同一件事印两遍；只留带颜色的徽章。
        .line(
            M.status(
                "同行中" if value.is_active else "未同行",
                tone="positive" if value.is_active else "muted",
            )
        )
        .actions(message_actions(actions))
        .build()
    )


def conversation(
    copy: CompanionCopy,
    result: CompanionConversation,
    actions: tuple[CommandAction, ...],
) -> DocumentMessage:
    definition = result.view.definition
    return (
        M.document()

        .section(definition.title, icon=copy.icons["交谈"])
        .small(f"“{result.line}”")
        .small(definition.dialogue.preference)
        .actions(message_actions(actions))
        .build()
    )


def gift(
    copy: CompanionCopy,
    result: CompanionGiftResult,
    actions: tuple[CommandAction, ...],
) -> DocumentMessage:
    definition = result.view.definition
    builder = M.document()
    if not result.accepted:
        return (
            builder.section(definition.title, icon=copy.icons["赠礼"])
            .line(M.status("婉拒", tone="warning"))
            .line(
                text(copy, "赠礼", "婉拒", {"名称": definition.name, "物品": result.item.name})
            )
            .small(f"“{result.dialogue}”")
            .small(text(copy, "赠礼", "物品未消耗"))
            .actions(message_actions(actions))
            .build()
        )
    if result.grade is None:
        raise RuntimeError("已接受的道侣赠礼缺少品级结果")
    if result.replayed:
        builder.section(definition.title, icon=copy.icons["赠礼"]).line(
            M.status("已处理", tone="info"), " ", text(copy, "赠礼", "已处理")
        )
    else:
        builder.section(definition.title, icon=copy.icons["赠礼"]).line(
            M.status("已收下", tone="positive"),
            " ",
            text(
                copy,
                "赠礼",
                "收下", {"名称": definition.name, "数量": result.quantity, "品级": result.grade.name, "物品": result.item.name},
            ),
        ).small(f"“{result.dialogue}”").row(
            (
                text(copy, "赠礼", "基础好感"),
                M.text(_affection(result.base_affection), tone="companion"),
            ),
            (
                text(copy, "赠礼", "品级倍率", {"品级": result.grade.name}),
                result.grade.ability_multiplier,
            ),
        ).row(
            (text(copy, "赠礼", "喜好程度"), result.preference),
            (
                text(copy, "赠礼", "喜好倍率"),
                result.preference_multiplier,
            ),
        ).row(
            (
                text(copy, "赠礼", "实际好感"),
                M.text(f"+{_affection(result.affection_gain)}", tone="positive"),
            ),
            (
                text(copy, "赠礼", "当前好感"),
                M.progress(
                    float(result.affection_after),
                    100,
                    tone="companion",
                    display="value",
                ),
            ),
        )
    if result.first_full:
        builder.line(
            M.status("好感圆满", tone="positive"), " ", text(copy, "赠礼", "首次圆满")
        ).small(f"“{definition.dialogue.full_affection}”")
        if result.reward_item is None or result.reward_grade is None:
            raise RuntimeError("道侣首次圆满结果缺少回礼")
        builder.field(
            text(copy, "赠礼", "获得回礼"),
            (
                M.command(
                    M.text(result.reward_item.name),
                    f"查看 {result.reward_item.name}",
                ),
                *M.text(f" × {result.reward_quantity}"),
            ),
        )
    if result.treasure_activation is not None:
        activation = result.treasure_activation
        builder.section("灵宝", icon="game.box").field(
            activation.name, activation.summary
        )
    builder.small("就近寻访道侣、投其所好赠礼；好感达到 100 才能邀约同行")
    return builder.actions(message_actions(actions)).build()


def invitation(
    copy: CompanionCopy,
    result: CompanionInvitationResult,
    actions: tuple[CommandAction, ...],
) -> DocumentMessage:
    definition = result.view.definition
    builder = (
        M.document()

        .section(definition.title, icon=copy.icons["邀约"])
        .small(f"“{result.dialogue}”")
    )
    if result.already_active:
        builder.line(
            M.status("同行中", tone="info"),
            " ",
            text(copy, "邀约", "已经同行", {"名称": definition.name}),
        )
    elif result.first_invitation:
        builder.line(
            M.status("邀约成功", tone="positive"), " ", text(copy, "邀约", "首次同行")
        ).row(("同行", definition.name))
    else:
        builder.line(
            M.status("邀约成功", tone="positive"),
            " ",
            text(copy, "邀约", "再次同行", {"名称": definition.name}),
        )
    return builder.actions(message_actions(actions)).build()


def farewell(
    copy: CompanionCopy,
    result: CompanionFarewellResult,
    actions: tuple[CommandAction, ...],
) -> DocumentMessage:
    definition = result.definition
    return (
        M.document()

        .section(definition.title, icon=copy.icons["暂别"])
        .line(M.status("已经暂别", tone="muted"))
        .small(f"“{result.dialogue}”")
        .small(
            text(
                copy,
                "暂别",
                "返回故地", {"名称": definition.name, "地点": definition.location_name},
            )
        )
        .actions(message_actions(actions))
        .build()
    )


def roster(
    copy: CompanionCopy, views: tuple[CompanionRosterView, ...]
) -> DocumentMessage:
    section = copy.text["道侣"]
    icon = copy.icons["身份"]
    builder = M.document().section(section["标题"], icon=icon)
    if not views:
        return builder.line(section["空"]).build()
    for index, view in enumerate(views, start=1):
        definition = view.definition
        status = section["同行"] if view.is_active else section["未同行"]
        parts = [
            M.command(definition.name, f"查看 {definition.companion_id}"),
            M.text(
                f" · {definition.title} · {view.realm_name}{view.level}级"
                f" · {section['好感']} {_affection(view.relation.current_affection)}"
                f" · {section['所在地']} {definition.location_name}"
                f" · {status}"
            ),
        ]
        if view.can_invite:
            parts.extend(
                (
                    M.text(" · "),
                    M.command(section["邀约"], f"邀约 {definition.companion_id}"),
                )
            )
        if view.is_active:
            parts.extend(
                (
                    M.text(" · "),
                    M.command(section["道侣存档"], "道侣存档"),
                    M.text(" · "),
                    M.command(section["暂别"], f"暂别 {definition.companion_id}"),
                )
            )
        builder.item(index, *parts)
    return builder.small(section["提示"]).build()


def _affection(value: Decimal) -> str:
    return format(value, "f").rstrip("0").rstrip(".") or "0"


__all__ = ["conversation", "error", "farewell", "gift", "invitation", "roster", "text", "view"]
