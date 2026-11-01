"""闭关命令回复构造。"""

from __future__ import annotations

from collections.abc import Sequence
from ...actions import CommandAction

from ...presentation import error_document

from message import DocumentMessage, M

from collections.abc import Mapping

from game.features.biguan import (
    RetreatAction,
    RetreatCopy,
    RetreatFeature,
    RetreatProgress,
    RetreatSettlement,
    RetreatStarted,
)

from ...actions import message_actions
from ...character_overview import _resource_fields
from ...presentation import duration, span


def text(copy: RetreatCopy, section: str, key: str, values: Mapping[str, object] | None = None) -> str:
    return copy.text[section][key].format_map(values or {})


def error(
    copy: RetreatCopy, message: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    # 形状统一走 error_document（game/cmd/presentation.py），行为与原来一致。
    return error_document(
        f"{text(copy, '错误', '标题')}: 闭关失败",
        "game.pin_doc",
        "",
        message,
        tone="danger",
        actions=actions,
        status_in_title=False,
    )


def started(
    copy: RetreatCopy,
    value: RetreatStarted,
    actions: tuple[RetreatAction, ...],
) -> DocumentMessage:
    builder = (
        M.document()

        .inline_section("闭关状态", M.status("进行中", tone="positive"), icon="game.seed")
        .section(value.location_name, icon="game.role")
        .row(
            (text(copy, "开始", "参与用户"), value.participant_count),
            # 人物数由领域层显式给出，不在展示层用正式角色数相减。
            (
                text(copy, "开始", "共修人物"),
                value.character_count,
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
    copy: RetreatCopy,
    feature: RetreatFeature,
    value: RetreatProgress,
    actions: tuple[RetreatAction, ...],
) -> DocumentMessage:
    if value.completed_rounds >= value.maximum_rounds:
        progress_tail = (
            "闭关状态",
            "已出关" if value.settled else "可以出关",
        )
    else:
        progress_tail = (
            text(copy, "进度", "剩余时间"),
            duration(value.remaining_seconds),
        )
    builder = (
        M.document()

        .section(value.location_name, icon="game.seed")
        .row(
            (
                text(copy, "进度", "轮次"),
                M.progress(
                    value.completed_rounds,
                    value.maximum_rounds,
                    tone="cultivation",
                    display="value",
                ),
            ),
            progress_tail,
        )
        .row(
            (text(copy, "进度", "参与用户"), value.participant_count),
            (text(copy, "进度", "累计感悟"), value.group_insight_count),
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
                    "剩余": value.remaining_rounds,
                },
            )
        )
        .section(text(copy, "进度", "本人感悟"), icon="game.manual")
    )
    if value.own_insights:
        for index, insight in enumerate(value.own_insights, start=1):
            builder.item(
                index,
                f"第{insight.round_number}轮 · "
                f"{feature.cultivation_label(insight.content_id, insight.grade_id)}",
            )
    else:
        builder.line(
            M.status("暂无", tone="muted"), " ", text(copy, "进度", "没有感悟")
        )
    if value.settled:
        note = ""
    elif value.can_end:
        note = text(copy, "进度", "可以出关")
        builder = builder.closing(M.text("可出关"), " ", note)
    else:
        note = text(copy, "进度", "等待领队")
        builder.line(M.status("等待中", tone="warning"), " ", note)
    return builder.actions(message_actions(actions)).build()


def settlement_summary(
    copy: RetreatCopy,
    feature: RetreatFeature,
    value: RetreatSettlement,
) -> DocumentMessage:
    """出关总结：单屏紧凑，不按用户分页。"""

    insight_count = sum(len(user.insights) for user in value.users)
    builder = (
        M.document()
        .inline_section(
            text(copy, "总结", "标题"),
            M.status("已出关", tone="positive"),
            icon="game.success",
        )
        .section(value.location_name, icon="game.seed")
        .row(
            (
                text(copy, "总结", "轮次"),
                M.progress(
                    value.completed_rounds,
                    value.maximum_rounds,
                    tone="cultivation",
                    display="value",
                ),
            ),
            (text(copy, "总结", "参与用户"), value.participant_count),
        )
    )
    user_count = len(value.users)
    character_total = sum(len(user.characters) for user in value.users)
    experience_total = sum(
        character.experience_gained
        for user in value.users
        for character in user.characters
    )
    if user_count == 1:
        for user in value.users:
            if user.treasure_activation is not None:
                activation = user.treasure_activation
                builder.field(
                    "灵宝",
                    M.command(
                        activation.name, f"查看 {activation.name}"
                    )
                    + M.text(f" · {activation.summary}"),
                )
            for character in user.characters:
                title = text(copy, "用户", "道侣" if character.companion else "人物")
                level = (
                    str(character.level_after)
                    if character.level_before == character.level_after
                    else f"{character.level_before} → {character.level_after}"
                )
                section_title = (
                    title if character_total <= 1 else f"{title} · {character.name}"
                )
                builder.section(section_title, icon="game.role").row(
                    (
                        text(copy, "用户", "等级"),
                        level,
                    ),
                    (
                        text(copy, "用户", "经验"),
                        M.text(f"+{character.experience_gained}", tone="positive"),
                    ),
                )
                _resource_fields(
                    builder,
                    (
                        ("血气", character.health),
                        ("神魂", character.soul or 0),
                        ("精神", character.spirit),
                    ),
                    {
                        "血气上限": max(character.health_max, character.health),
                        "神魂上限": max(character.soul_max, character.soul or 0),
                        "精神上限": max(character.spirit_max, character.spirit),
                    },
                )
                if character.injury_changes:
                    builder.section(text(copy, "用户", "疗伤"), icon="game.blood_drop")
                    for name, before, after in character.injury_changes:
                        builder.line(
                            M.command(name, f"查看 {name}"),
                            M.text(f" {before}→{after}"),
                        )
                if character.injuries:
                    builder.section(text(copy, "用户", "剩余伤势"), icon="game.blood_drop")
                    for name, stacks in character.injuries:
                        builder.line(
                            M.command(name, f"查看 {name}"),
                            M.text(f" × {stacks}"),
                        )
                if not character.companion and 1 < character_total <= 4:
                    builder.field(
                        text(copy, "用户", "功法"), len(user.insights)
                    )
                elif not character.companion and not insight_count:
                    builder.field(
                        text(copy, "用户", "功法"), text(copy, "用户", "无")
                    )
        if insight_count:
            builder.section(text(copy, "总结", "感悟次数"), icon="game.manual")
            for user in value.users:
                for insight in user.insights:
                    name = feature.cultivation_label(
                        insight.content_id, insight.grade_id
                    )
                    builder.line(
                        f"第{insight.round_number}轮 "
                        f"{text(copy, '用户', insight.outcome or '复悟')} ",
                        M.command(name, f"查看|使用 {name}"),
                    )
    elif user_count <= 3:
        builder.section(text(copy, "用户", "人物"), icon="game.role")
        for user in value.users:
            main = next(
                (character for character in user.characters if not character.companion),
                user.characters[0],
            )
            level = (
                str(main.level_after)
                if main.level_before == main.level_after
                else f"{main.level_before} → {main.level_after}"
            )
            gained = sum(
                character.experience_gained for character in user.characters
            )
            parts: list[object] = [
                M.command(main.name, f"查看 {main.name}"),
                " · ",
                f"{text(copy, '用户', '等级')} {level}",
                " · ",
                M.text(f"{text(copy, '用户', '经验')} +{gained}", tone="positive"),
            ]
            companions = [
                character.name
                for character in user.characters
                if character.companion
            ]
            if companions:
                parts.extend(
                    [
                        "（",
                        text(copy, "用户", "道侣"),
                        "：",
                        M.command(companions[0], f"查看 {companions[0]}"),
                        "）",
                    ]
                )
            builder.line(*parts)
    else:
        builder.field(
            text(copy, "总结", "总修为"),
            M.text(f"+{experience_total}", tone="positive"),
        )
        builder.field(text(copy, "总结", "总感悟"), insight_count)
    return builder.build()


def _resource(value: float) -> str:
    return (
        str(int(value))
        if value.is_integer()
        else f"{value:.3f}".rstrip("0").rstrip(".")
    )


__all__ = ["error", "progress", "settlement_summary", "started", "text"]
