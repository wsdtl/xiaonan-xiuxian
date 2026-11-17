"""普通探险命令回复构造。"""

from __future__ import annotations

from collections.abc import Sequence

from ...actions import CommandAction

from ...presentation import error_document

from message import DocumentMessage, M

from collections.abc import Mapping

from game.features.tanxian import (
    ExplorationAction,
    ExplorationCopy,
    ExplorationFeature,
    ExplorationProgress,
    ExplorationSettlement,
    ExplorationStarted,
)
from launch.paths import public_url

from ...actions import message_actions
from ...character_overview import _resource_fields
from ...presentation import duration, span
from ..roster import RosterEntry, compact_roster, roster_row


def text(copy: ExplorationCopy, section: str, key: str, values: Mapping[str, object] | None = None) -> str:
    return copy.text[section][key].format_map(values or {})


def error(
    copy: ExplorationCopy, message: str, actions: Sequence[CommandAction] = ()
) -> DocumentMessage:
    # 形状统一走 error_document（game/cmd/presentation.py），行为与原来一致。
    return error_document(        text(copy, "错误", "标题"), "game.pin_doc", "探险失败", message, tone="danger",
        actions=actions,
    )


def started(
    copy: ExplorationCopy,
    value: ExplorationStarted,
    actions: tuple[ExplorationAction, ...],
) -> DocumentMessage:
    builder = (
        M.document()

        .inline_section("探险状态", M.status("进行中", tone="positive"), icon="game.seed")
        .section(value.location_name, icon="game.compass")
        .row(
            *roster_row(
                text(copy, "开始", "参与用户"),
                text(copy, "开始", "同行道侣"),
                value.participant_count,
                value.companion_count,
            )
        )
    )
    return (
        builder.row(
            (text(copy, "开始", "预计场数"), value.battle_count),
            (text(copy, "开始", "预计用时"), span(value.started_at, value.ends_at)),
        )
        .small(
            text(
                copy,
                "开始",
                "说明",
                {"用时": span(value.started_at, value.ends_at)},
            )
        )
        .actions(message_actions(actions))
        .build()
    )


def progress(
    copy: ExplorationCopy,
    value: ExplorationProgress,
    actions: tuple[ExplorationAction, ...],
) -> DocumentMessage:
    builder = (
        M.document()

        .section(value.location_name, icon="game.seed")
        .row(
            (
                text(copy, "进度", "进度"),
                M.progress(
                    value.unlocked_battles,
                    value.total_battles,
                    tone="cultivation",
                    display="value",
                ),
            ),
            (
                text(copy, "进度", "剩余时间"),
                duration(value.remaining_seconds),
            ),
        )
        .row(
            (text(copy, "进度", "用户存活"), value.surviving_users),
            (text(copy, "进度", "道侣存活"), value.surviving_companions),
        )
        .row(
            (text(copy, "进度", "战败敌人"), value.defeated_enemies),
            (
                text(copy, "进度", "累计灵石"),
                M.text(value.spirit_stones, tone="cultivation"),
            ),
        )
        .row(
            (text(copy, "进度", "累计物品"), value.item_quantity),
        )
        .line(
            M.status(
                ("可结算" if value.can_settle else "等待结算")
                if value.ended
                else "进行中",
                tone="positive" if value.ended and value.can_settle else "warning",
            ),
            " ",
            text(
                copy,
                "进度",
                ("已完成" if value.can_settle else "等待结算"),
                {
                    "总场数": value.total_battles,
                },
            )
            if value.ended
            else text(
                copy,
                "进度",
                "已打",
                {
                    "已打": value.unlocked_battles,
                    "未开始": value.remaining_battles,
                },
            ),
        )
    )
    return builder.actions(message_actions(actions)).build()


def _append_reports(builder, copy: ExplorationCopy, value: ExplorationSettlement) -> None:
    ids = value.battle_report_ids
    if not ids:
        return
    builder.section(text(copy, "总结", "战报"), icon="game.scroll")
    for index, report_id in enumerate(ids, start=1):
        builder.line(
            text(copy, "总结", "场次", {"场次": index}),
            " · ",
            M.link(
                text(copy, "总结", "打开战报"),
                public_url("battle", report_id),
            ),
        )


def early_page(copy: ExplorationCopy, value: ExplorationSettlement) -> DocumentMessage:
    """提前结束的卡：没跑满就停，战果与奖励一概不计（那些只在跑满时才揭晓）。"""

    builder = (
        M.document()

        .inline_section(
            text(copy, "总结", "提前"),
            M.status(
                text(
                    copy,
                    "总结",
                    "提前场数",
                    {
                        "场数": value.battle_count,
                        "剩余": value.remaining_battles,
                    },
                ),
                tone="warning",
            ),
            icon="game.pin_doc",
        )
        .section(value.location_name, icon="game.seed")
        .line(
            text(
                copy,
                "总结",
                "提前说明",
                {
                    "场数": value.battle_count,
                    "剩余": value.remaining_battles,
                },
            )
        )
    )
    _append_reports(builder, copy, value)
    return builder.build()


def settlement_summary(
    copy: ExplorationCopy,
    feature: ExplorationFeature,
    value: ExplorationSettlement,
) -> DocumentMessage:
    """探险总结：单屏紧凑，不按用户分页。"""

    # 一场都没跑完：别报「战败」（明明没人打），单独给一张说明卡。
    if value.early and not value.battle_count:
        return early_page(copy, value)
    survived = any(
        character.alive for user in value.users for character in user.characters
    )
    builder = (
        M.document()
        .inline_section(
            text(copy, "总结", "标题"),
            M.status(
                text(
                    copy,
                    "总结",
                    "提前场数",
                    {
                        "场数": value.battle_count,
                        "剩余": value.remaining_battles,
                    },
                )
                if value.early
                else ("完成" if survived else "战败"),
                tone=(
                    "warning"
                    if value.early
                    else ("positive" if survived else "danger")
                ),
            ),
            icon="game.pin_doc" if value.early else ("game.success" if survived else "game.pin_doc"),
        )
        .section(value.location_name, icon="game.seed")
        .row(
            *roster_row(
                text(copy, "总结", "参与用户"),
                text(copy, "开始", "同行道侣"),
                value.participant_count,
                value.companion_count,
            )
        )
        .row(
            (text(copy, "总结", "战斗"), f"{value.battle_count}场"),
            (text(copy, "总结", "杀敌"), value.defeated_enemies),
        )
        .field(
            text(copy, "总结", "结局"),
            M.status(
                text(copy, "总结", "提前")
                if value.early
                else text(copy, "总结", "完成" if survived else "战败"),
                tone="warning" if value.early else ("positive" if survived else "danger"),
            ),
        )
        .row(
            (text(copy, "总结", "总物品"), value.total_item_quantity),
            (
                text(copy, "总结", "总灵石"),
                M.text(value.total_spirit_stones, tone="cultivation"),
            ),
        )
    )
    _append_reports(builder, copy, value)
    if value.early:
        builder.line(
            text(
                copy,
                "总结",
                "提前说明",
                {
                    "场数": value.battle_count,
                    "剩余": value.remaining_battles,
                },
            )
        )
    if not survived:
        builder.line(text(copy, "总结", "战败处理"))
    user_count = len(value.users)
    character_total = sum(len(user.characters) for user in value.users)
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
                builder.section(
                    title if character_total <= 1 else f"{title} · {character.name}",
                    icon="game.role",
                )
                builder.row(
                    (
                        "状态",
                        M.status(
                            "存活" if character.alive else text(copy, "用户", "频死"),
                            tone="positive" if character.alive else "danger",
                        ),
                    ),
                    (
                        text(copy, "用户", "武器经验"),
                        M.text(f"+{character.weapon_experience}", tone="positive"),
                    ),
                )
                _resource_fields(
                    builder,
                    (
                        ("血气", character.health),
                        ("精神", character.spirit),
                        ("神魂", character.soul),
                    ),
                    {
                        "血气上限": character.health_max,
                        "精神上限": character.spirit_max,
                        "神魂上限": character.soul_max,
                    },
                )
                if character.injuries:
                    builder.section(
                        text(copy, "用户", "当前伤势"), icon="game.blood_drop"
                    )
                    for name, stacks in character.injuries:
                        builder.line(
                            M.command(
                                f"{name} × {stacks}",
                                f"查看 {name}",
                            )
                        )
                else:
                    builder.inline_section(
                        text(copy, "用户", "当前伤势"),
                        M.status("无", tone="positive"),
                        icon="game.blood_drop",
                    )
    elif user_count <= 3:
        entries = []
        for user in value.users:
            main = next(
                (character for character in user.characters if not character.companion),
                user.characters[0],
            )
            companions = [
                character.name
                for character in user.characters
                if character.companion
            ]
            entries.append(
                RosterEntry(
                    name=main.name,
                    companion=companions[0] if companions else "",
                    detail=(
                        M.status(
                            "存活" if main.alive else text(copy, "用户", "频死"),
                            tone="positive" if main.alive else "danger",
                        ),
                        " · ",
                        text(copy, "用户", "武器经验"),
                        " ",
                        M.text(f"+{main.weapon_experience}", tone="positive"),
                    ),
                )
            )
        compact_roster(
            builder,
            text(copy, "用户", "人物"),
            text(copy, "用户", "道侣"),
            tuple(entries),
        )
    consumed: dict[tuple[str, str], int] = {}
    drops: dict[tuple[str, str], int] = {}
    for user in value.users:
        for item_id, grade_id, quantity in user.consumed:
            key = (item_id, grade_id)
            consumed[key] = consumed.get(key, 0) + quantity
        for item_id, grade_id, quantity in user.drops:
            key = (item_id, grade_id)
            drops[key] = drops.get(key, 0) + quantity
    if consumed:
        builder.section(text(copy, "总结", "队伍消耗"), icon="game.bag")
        for (item_id, grade_id), quantity in sorted(consumed.items()):
            label = feature.item_label(item_id, grade_id)
            builder.line(
                M.command(label, f"查看 {label}"),
                f" × {quantity}",
            )
    if any(user.weapons for user in value.users):
        builder.section(text(copy, "总结", "所得武器"), icon="game.swords")
        for user in value.users:
            for weapon_id, stage, level in user.weapons:
                label = text(copy, "用户", "所得武器", {
                    "人物": user.character_name, "武器": feature.weapon_name(weapon_id),
                    "器阶": stage, "等级": level,
                })
                builder.line(M.command(label, f"查看 {weapon_id}"))
    if drops or value.total_spirit_stones:
        builder.section(text(copy, "总结", "队伍所得"), icon="game.bag")
        if value.total_spirit_stones:
            builder.field(
                text(copy, "用户", "灵石"),
                M.text(value.total_spirit_stones, tone="cultivation"),
            )
        for (item_id, grade_id), quantity in sorted(drops.items()):
            label = feature.item_label(item_id, grade_id)
            builder.line(
                M.command(label, f"查看 {label}"),
                f" × {quantity}",
            )
    return builder.build()


def _resource(value: float) -> str:
    return (
        str(int(value))
        if value.is_integer()
        else f"{value:.3f}".rstrip("0").rstrip(".")
    )


__all__ = ["error", "progress", "settlement_summary", "started", "text"]
