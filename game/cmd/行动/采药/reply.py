"""采药命令回复构造。"""

from __future__ import annotations

from collections.abc import Sequence
from ...actions import CommandAction

from ...presentation import error_document

from game.features.caiyao import GatheredItem

from message import DocumentMessage, M

from collections.abc import Mapping

from game.features.caiyao import (
    GatheringProgress,
    GatheringSettlement,
    GatheringStarted,
    HerbGatheringAction,
    HerbGatheringCopy,
    HerbGatheringFeature,
)

from ...actions import message_actions
from ...presentation import duration, span


def text(copy: HerbGatheringCopy, section: str, key: str, values: Mapping[str, object] | None = None) -> str:
    return copy.text[section][key].format_map(values or {})


def error(
    copy: HerbGatheringCopy, message: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    # 形状统一走 error_document（game/cmd/presentation.py），行为与原来一致。
    return error_document(
        f"{text(copy, '错误', '标题')}: 采药失败",
        "game.pin_doc",
        "",
        message,
        tone="danger",
        actions=actions,
        status_in_title=False,
    )


def started(
    copy: HerbGatheringCopy,
    value: GatheringStarted,
    actions: tuple[HerbGatheringAction, ...],
) -> DocumentMessage:
    builder = (
        M.document()

        .inline_section("采集", M.status("进行中", tone="positive"), icon="game.seed")
        .section(value.place_name, icon="game.box")
        .field(text(copy, "开始", "地形"), value.terrain)
        .row(
            (text(copy, "开始", "参与用户"), value.participant_count),
            # 人物与道侣分开数：采集单位里含相助道侣，减掉才是人物。
            (
                text(copy, "开始", "采集人物"),
                value.gathering_unit_count - value.companion_count,
            ),
        )
        .row(
            (text(copy, "开始", "轮次"), value.maximum_rounds),
            (
                text(copy, "开始", "预计用时"),
                span(value.started_at, value.maximum_ends_at),
            ),
        )
    )
    if value.companion_count:
        builder.field(text(copy, "开始", "同行道侣"), value.companion_count)
    return (
        builder.small(
            text(
                copy,
                "开始",
                "说明",
                {"用时": span(value.started_at, value.maximum_ends_at)},
            )
        )
        .actions(message_actions(actions))
        .build()
    )


def progress(
    copy: HerbGatheringCopy,
    feature: HerbGatheringFeature,
    value: GatheringProgress,
    actions: tuple[HerbGatheringAction, ...],
) -> DocumentMessage:
    builder = (
        M.document()

        .section(value.place_name, icon="game.seed")
        .field(text(copy, "进度", "地形"), value.terrain)
        .row(
            (
                text(copy, "进度", "轮次"),
                M.progress(
                    value.completed_rounds,
                    value.maximum_rounds,
                    tone="wood",
                    display="value",
                ),
            ),
            (text(copy, "进度", "剩余时间"), duration(value.remaining_seconds)),
        )
        .row(
            (text(copy, "进度", "参与用户"), value.participant_count),
            (text(copy, "进度", "累计数量"), value.group_quantity),
        )
    )
    if value.companion_count:
        builder.field(text(copy, "开始", "同行道侣"), value.companion_count)
    builder = (
        builder.line(
            text(
                copy,
                "进度",
                "剩余轮次",
                {
                    "完成": value.completed_rounds,
                    "总轮次": value.maximum_rounds,
                    "剩余": value.maximum_rounds - value.completed_rounds,
                },
            )
        )
        .section(text(copy, "进度", "本人所得"), icon="game.box")
    )
    if value.own_items:
        for index, item in enumerate(value.own_items, start=1):
            builder.item(index, *_item_parts(feature, item))
    else:
        builder.line(
            M.status("暂无", tone="muted"), " ", text(copy, "进度", "没有所得")
        )
    if value.settled:
        note = text(copy, "进度", "已经结束")
        builder.line(M.status("已完成", tone="positive"), " ", note)
    elif value.can_end:
        note = text(copy, "进度", "可以结束")
        builder = builder.closing(M.text("可结束"), " ", note)
    else:
        note = text(copy, "进度", "等待领队")
        builder.line(M.status("等待中", tone="warning"), " ", note)
    return builder.actions(message_actions(actions)).build()


def settlement(
    copy: HerbGatheringCopy,
    feature: HerbGatheringFeature,
    value: GatheringSettlement,
) -> DocumentMessage:
    builder = (
        M.document()
        .inline_section(
            "采集", M.status("已完成", tone="positive"), icon="game.success"
        )
        .section(value.place_name, icon="game.seed")
        .field(text(copy, "总结", "地形"), value.terrain)
        .row(
            (
                text(copy, "总结", "轮次"),
                M.progress(
                    value.completed_rounds,
                    value.maximum_rounds,
                    tone="wood",
                    display="value",
                ),
            ),
            (text(copy, "总结", "参与用户"), value.participant_count),
        )
        .field(
            text(copy, "总结", "灵植总数"),
            M.text(value.total_quantity, tone="wood"),
        )
    )
    user_count = len(value.users)
    if user_count == 1:
        for user in value.users:
            builder.section(text(copy, "用户", "人物"), icon="game.role")
            builder.line(
                M.command(user.character_name, f"查看 {user.character_name}")
            )
            if user.treasure_activation is not None:
                activation = user.treasure_activation
                builder.line(
                    M.command(activation.name, f"查看 {activation.name}"),
                    " ",
                    activation.summary,
                )
            if user.assisting_companion_name:
                builder.section(text(copy, "用户", "道侣相助"), icon="game.role")
                builder.line(
                    M.command(
                        user.assisting_companion_name,
                        f"查看 {user.assisting_companion_name}",
                    )
                )
            builder.section(text(copy, "用户", "灵植"), icon="game.box")
            if user.items:
                for index, item in enumerate(user.items, start=1):
                    builder.item(index, *_item_parts(feature, item))
            else:
                builder.line(
                    M.status("无", tone="muted"),
                    " ",
                    text(copy, "用户", "无"),
                )
    elif user_count <= 3:
        builder.section(text(copy, "用户", "人物"), icon="game.role")
        for user in value.users:
            parts: list[object] = [
                M.command(user.character_name, f"查看 {user.character_name}"),
                " · ",
                text(copy, "用户", "数量"),
                " ",
                sum(item.quantity for item in user.items),
            ]
            if user.assisting_companion_name:
                parts.extend(
                    [
                        "（",
                        text(copy, "用户", "道侣相助"),
                        "：",
                        M.command(
                            user.assisting_companion_name,
                            f"查看 {user.assisting_companion_name}",
                        ),
                        "）",
                    ]
                )
            builder.line(*parts)
    return builder.build()


def _item_parts(feature: HerbGatheringFeature, item: GatheredItem) -> tuple[object, ...]:
    return (
        M.command(
            M.text(feature.item_label(item.item_id, item.grade_id)),
            f"查看|使用 {feature.item_name(item.item_id)}",
        ),
        f" × {item.quantity}",
    )


__all__ = ["error", "progress", "settlement", "started", "text"]
