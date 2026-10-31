"""切磋命令回复构造。"""

from __future__ import annotations

from ...actions import CommandAction
from ...presentation import error_document

from typing import Sequence

from game.features.qiecuo import DuelChallenge, DuelFeature, DuelResult
from launch.paths import public_url
from message import Action, DocumentMessage, M

from ...presentation import natural_deadline, sentence


def challenge(
    feature: DuelFeature,
    value: DuelChallenge,
    target_name: str,
    target_leader_name: str,
) -> DocumentMessage:
    text = feature.text
    builder = (
        M.document()
        .inline_section(
            text("发起", "状态栏"),
            M.status(text("发起", "状态"), tone="warning"),
            icon="game.swords",
        )
        .section(text("发起", "标题"), icon="game.role")
        .field(
            text("发起", "对象"),
            M.command(target_name, f"查看 {target_name}"),
        )
        .field(
            text("发起", "接受人"),
            M.command(target_leader_name, f"查看 {target_leader_name}"),
        )
        .line(
            text(
                "发起",
                "双方",
                {
                    "我方人数": len(value.user_participants),
                    "对方人数": len(value.target_participants),
                },
            )
        )
        .field(text("发起", "有效时间"), natural_deadline(value.expires_at))
    )
    if value.target_user_id != value.target_leader_user_id:
        builder.small(
            text(
                "发起",
                "由队长接受",
                {"目标": target_name, "队长": target_leader_name},
            )
        )
    else:
        builder.small(text("发起", "说明", {"目标": target_name}))
    return builder.actions(
        (
            Action("duel.accept", text("发起", "接受"), "切磋 接受"),
            Action(
                "duel.reject",
                text("发起", "拒绝"),
                "切磋 拒绝",
                style="secondary",
            ),
            Action(
                "duel.withdraw",
                text("发起", "撤回"),
                "切磋 撤回",
                style="secondary",
            ),
        )
    ).build()


def result(
    feature: DuelFeature,
    value: DuelResult,
    challenger_name: str,
    target_name: str,
) -> DocumentMessage:
    text = feature.text
    winner = feature.winner_label(value.winner, challenger_name, target_name)
    return (
        M.document()
        .inline_section(
            text("结果", "状态栏"),
            M.status(text("结果", "已结束"), tone="positive"),
            icon="game.swords",
        )
        .inline_section(
            text("结果", "标题"),
            M.status(text("结果", "战果"), tone="positive"),
            icon="game.seed",
        )
        .line(text("结果", "胜方", {"胜方": winner}))
        .row(
            (challenger_name, len(value.user_participants)),
            (target_name, len(value.target_participants)),
        )
        .row(
            (text("结果", "行动"), value.actions),
            (text("结果", "战斗事件"), value.events),
        )
        .field(
            text("结果", "战报"),
            M.link(
                text("结果", "打开战报"),
                public_url("battle", value.report_id),
            ),
        )
        .build()
    )


def rejected(feature: DuelFeature) -> DocumentMessage:
    text = feature.text
    return (
        M.document()
        .inline_section(
            text("拒绝", "状态栏"),
            M.status(text("拒绝", "状态"), tone="muted"),
            icon="game.seed",
        )
        .build()
    )


def withdrawn(feature: DuelFeature, target_name: str) -> DocumentMessage:
    text = feature.text
    return (
        M.document()
        .inline_section(
            text("撤回", "状态栏"),
            M.status(text("撤回", "状态"), tone="muted"),
            icon="game.seed",
        )
        .section(text("撤回", "状态栏"), icon="game.role")
        .line(text("撤回", "说明", {"目标": target_name}))
        .build()
    )


def error(
    feature: DuelFeature, message: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    return error_document(
        feature.text("错误", "标题"),
        "game.pin_doc",
        feature.text("错误", "失败"),
        sentence(message),
        tone="danger",
        actions=actions,
    )


__all__ = ["challenge", "error", "rejected", "result", "withdrawn"]
