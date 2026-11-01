"""铜雀台命令回复构造。"""

from __future__ import annotations

from ...actions import CommandAction, message_actions
from ...presentation import format_lines, linked_name_line

from typing import Sequence

from game.features.tongquetai import TongquetaiFeature, TongquetaiPreview, TongquetaiSettlement

from message import DocumentMessage, Action, M


def preview(feature: TongquetaiFeature, value: TongquetaiPreview) -> DocumentMessage:
    builder = (
        M.document()

        .inline_section("状态", M.status("待确认", tone="warning"), icon="game.pin_doc")
        .section(value.location_name, icon="game.pin")
        .line(feature.copy("预览", "登台"))
        .line(
            *linked_name_line(
                feature.copy("预览", "启阵", {"名称": "\u0000"}),
                value.companion_name,
            )
        )
        .row(
            (
                feature.copy("预览", "道侣"),
                (M.command(value.companion_name, f"查看 {value.companion_name}"),)
                + M.text(f" · {value.companion_level}级", tone="companion"),
            ),
            (
                feature.copy("预览", "修为"),
                M.text(value.cultivation, tone="cultivation"),
            ),
        )
        .section("两条归流", icon="game.pin_doc")
        .row(
            (feature.copy("预览", "护契所得"), value.protected.offered),
            (feature.copy("预览", "人物承接"), value.protected.accepted),
        )
        .field(feature.copy("预览", "溢散"), value.protected.discarded)
        .small(feature.copy("预览", "护契预示"))
        .row(
            (feature.copy("预览", "离契所得"), value.severed.offered),
            (feature.copy("预览", "人物承接"), value.severed.accepted),
        )
        .field(feature.copy("预览", "溢散"), value.severed.discarded)
        .small(feature.copy("预览", "离契预示"))
        .line(
            M.status(
                "护契可用" if value.has_medicine else "护契不可用",
                tone="positive" if value.has_medicine else "danger",
            ),
            " ",
            feature.copy("预览", "护契可用")
            if value.has_medicine
            else feature.copy("预览", "护契不足"),
        )
        .small(feature.copy("预览", "保留"))
        .small(feature.copy("预览", "警示"))
    )
    if value.treasure_activation is not None:
        activation = value.treasure_activation
        builder.section("灵宝", icon="game.box").field(
            M.command(activation.name, f"查看 {activation.name}"),
            activation.summary,
        )
    actions = tuple(
        Action(
            str(button["编号"]),
            str(button["名称"]),
            str(button["命令"]),
            behavior=str(button["行为"]),
            style=str(button["样式"]),
        )
        for button in feature.actions(has_medicine=value.has_medicine)
    )
    return builder.actions(actions).build()


def settled(feature: TongquetaiFeature, value: TongquetaiSettlement) -> DocumentMessage:
    builder = (
        M.document()

        .inline_section("结果", M.status("完成", tone="positive"), icon="game.success")
        .section(value.location_name, icon="game.pin_doc")
        .line(
            *linked_name_line(
                feature.copy("结算", "剥离", {"名称": "\u0000"}),
                value.companion_name,
            )
        )
        .row(
            (
                feature.copy("结算", "人物"),
                M.command(value.character_name, f"查看 {value.character_name}"),
            ),
            (
                feature.copy("结算", "道侣"),
                M.command(value.companion_name, f"查看 {value.companion_name}"),
            ),
        )
        .row(
            (
                feature.copy("结算", "获得修为"),
                M.text(value.accepted, tone="cultivation"),
            ),
            (feature.copy("结算", "溢散修为"), M.text(value.discarded, tone="muted")),
        )
        .line(
            *linked_name_line(
                feature.copy("结算", "重置", {"名称": "\u0000"}),
                value.companion_name,
            )
        )
    )
    if value.replayed:
        builder.line(
            M.status("已处理", tone="info"), " ", feature.copy("结算", "已处理")
        )
    elif value.mode == "护契":
        builder.line(
            M.status("道契保留", tone="positive"), " ", feature.copy("结算", "护契")
        ).line(
            *linked_name_line(
                feature.copy("结算", "护契回应", {"名称": "\u0000"}),
                value.companion_name,
            )
        ).field(
            "消耗",
            M.text(f"{value.medicine_grade_name}")
            + (M.command(value.medicine_name, f"查看 {value.medicine_name}"),)
            + M.text(" × 1"),
        )
    else:
        builder.line(
            M.status("道契断离", tone="warning"), " ", feature.copy("结算", "离契")
        ).line(
            *linked_name_line(
                feature.copy("结算", "离契回应", {"名称": "\u0000"}),
                value.companion_name,
            )
        ).line(
            *linked_name_line(
                feature.copy(
                    "结算",
                    "返回",
                    {"名称": "\u0000", "地点": value.companion_origin},
                ),
                value.companion_name,
            )
        )
    if value.treasure_activation is not None:
        activation = value.treasure_activation
        builder.section("灵宝", icon="game.box").field(
            M.command(activation.name, f"查看 {activation.name}"),
            activation.summary,
        )
    return builder.build()


def error(
    feature: TongquetaiFeature, message: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    builder = M.document().section(feature.copy("错误", "标题"), icon="game.pin_doc")
    builder.line(M.status("夺元失败", tone="danger"))
    format_lines(builder, message)
    hint = feature.copy("错误", "格式")
    # 正文已经是这句格式文案时别再补一遍：同一句话印两遍就是零信息。
    if hint not in message:
        builder.small(hint)
    if actions:
        builder.actions(message_actions(actions))
    return builder.build()


__all__ = ["error", "preview", "settled"]
