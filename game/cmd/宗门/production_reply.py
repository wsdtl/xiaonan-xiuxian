"""宗门资源生产命令回复。"""

from __future__ import annotations

from ..presentation import error_document

from message.schema import RichText

from collections.abc import Mapping
from typing import Any

from game.features.zongmen_shengchan import SectProductionAction
from message import DocumentMessage, M

from ..actions import message_actions
from ..presentation import duration, sentence

#: 灵植池的命名约定；回复层只做展示，把池名还原成地形名给玩家看。
_TERRAIN_PREFIX = "灵植-"


def viewed(
    copy: Mapping[str, Mapping[str, str]],
    value: Any,
    actions: tuple[SectProductionAction, ...],
) -> DocumentMessage:
    common = copy["通用"]
    builder = (
        M.document()

        .section(common["生产"], icon="game.pin")
        .field(
            common["周期标题"],
            common["周期"].format_map({"时长": duration(value.facility.period_seconds)}),
        )
    )
    if not value.started:
        builder.line(M.status(common["未开始"], tone="muted"))
    else:
        builder.line(M.status(common["生产中"], tone="positive"))
        builder.field(
            common["可收取"],
            M.text(
                common["待结算"].format_map({"轮数": value.pending_cycles}),
                tone="emphasis",
            ),
        )
        builder.field(
            common["下一轮"],
            common["剩余"].format_map({"时长": duration(value.next_cycle_seconds)}),
        )
        if value.pending_cycles == 0:
            builder.small(common["无待结算"])
    if value.facility.terrain_options:
        builder.field(common["地形"], _terrain(common, value.terrain, value.facility.kind))
    return builder.actions(message_actions(actions)).build()


def started(
    copy: Mapping[str, Mapping[str, str]],
    value: Any,
    actions: tuple[SectProductionAction, ...],
) -> DocumentMessage:
    common = copy["通用"]
    text = copy[value.view.facility.kind]
    return (
        M.document()

        .section(text["开启"], icon="game.success")
        .line(M.status(common["生产已开启"], tone="positive"))
        .small(
            common["开启说明"].format_map({"时长": duration(value.view.facility.period_seconds)})
        )
        .actions(message_actions(actions))
        .build()
    )


def collected(
    copy: Mapping[str, Mapping[str, str]],
    value: Any,
    actions: tuple[SectProductionAction, ...],
) -> DocumentMessage:
    common = copy["通用"]
    text = copy[value.view.facility.kind]
    builder = (
        M.document()

        .section(text["收取"], icon="game.success")
        .line(M.status(common["收取完成"], tone="positive"))
        .field(
            common["收取轮次"],
            common["结算轮数"].format_map({"轮数": value.settled_cycles}),
        )
    )
    if value.spirit_stones:
        builder.field(
            common["灵石标签"],
            M.text(value.spirit_stones, tone="cultivation"),
        )
    for index, output in enumerate(value.outputs, start=1):
        builder.item(
            index,
            M.command(
                M.text(f"{output.grade_name}{output.name}"),
                f"查看 {output.name}",
            ),
            f" × {output.quantity}",
        )
    if not value.outputs and not value.spirit_stones:
        builder.line(M.status(common["无产出"], tone="muted"), " ", common["没有产出"])
    if value.view.facility.terrain_options:
        builder.field(common["地形"], _terrain(common, value.view.terrain, value.view.facility.kind))
    builder.field(
        common["宗主灵石"], M.text(value.spirit_stones_after, tone="cultivation")
    )
    builder.small(common["轮次说明"])
    return builder.actions(message_actions(actions)).build()


def placed(
    copy: Mapping[str, Mapping[str, str]],
    value: Any,
    actions: tuple[SectProductionAction, ...],
) -> DocumentMessage:
    """地形选定或清空后的回执。"""

    common = copy["通用"]
    result = value
    value = result.view
    selected = bool(value.terrain)
    builder = (
        M.document()

        .section(common["选地形"], icon="game.success")
        .line(
            # 地形状态做成一枚分支按钮：点一下回「选地形／清地形」二选一菜单，只填入。
            M.command(
                common["地形已定"] if selected else common["已回全随机"],
                f"{value.facility.kind} 选地形|{value.facility.kind} 清地形",
            ),
        )
    )
    context = {"设施": value.facility.kind, "资源": "灵植" if value.facility.kind == "灵田" else "灵矿",
               "地形": _terrain_name(value.terrain)}
    builder.line(common["地形已选" if selected else "地形已清"].format_map(context))
    builder.field(common["地形"], _terrain(common, value.terrain, value.facility.kind))
    builder.field(common["收取轮次"], common["结算轮数"].format_map({"轮数": result.settled_cycles}))
    if result.spirit_stones:
        builder.field(common["灵石标签"], M.text(result.spirit_stones, tone="cultivation"))
    for index, output in enumerate(result.outputs, start=1):
        builder.item(index, M.command(M.text(f"{output.grade_name}{output.name}"),
                                     f"查看 {output.name}"), f" × {output.quantity}")
    builder.field(common["宗主灵石"], M.text(result.spirit_stones_after, tone="cultivation"))
    return builder.actions(message_actions(actions)).build()


def terrains(
    copy: Mapping[str, Mapping[str, str]],
    value: Any,
    actions: tuple[SectProductionAction, ...],
) -> DocumentMessage:
    """列出可选地形，每条都是可以直接点的选地形命令。"""

    common = copy["通用"]
    builder = (
        M.document()

        .section(common["选地形"], icon="game.pin")
        .field(common["地形"], _terrain(common, value.terrain, value.facility.kind))
    )
    if not value.started:
        builder.line(M.status("未开始", tone="muted"), " ", common["未开始"])
    options = value.facility.terrain_options
    for index, option in enumerate(options, start=1):
        builder.item(
            index,
            M.command(
                _terrain_name(option), f"{value.facility.kind} 选地形 {option}"
            ),
        )
    builder.line(M.command(common["清空地形"], f"{value.facility.kind} 清地形"))
    return (
        builder.small(common["地形数量"].format_map({"数量": len(options), "资源": "灵植" if value.facility.kind == "灵田" else "灵矿"}))
        .actions(message_actions(actions))
        .build()
    )


def error(copy: Mapping[str, Mapping[str, str]], message: str) -> DocumentMessage:
    # 形状统一走 error_document（game/cmd/presentation.py），行为与原来一致。
    return error_document(
        copy["通用"]["错误"],
        "game.pin_doc",
        copy["通用"]["生产失败"],
        sentence(message),
        tone="danger",
    )


def _terrain_name(pool: str) -> str:
    return str(pool).removeprefix(_TERRAIN_PREFIX).removeprefix("灵矿-")


def _terrain(common: Mapping[str, str], pool: str, kind: str = "") -> RichText:
    if not pool:
        text = common["未选地形"]
        if kind == "灵脉":
            text = text.replace("灵植", "灵矿")
        return M.text(text, tone="muted")
    return M.text(
        common["已选地形"].format_map({"地形": _terrain_name(pool)}), tone="wood"
    )


__all__ = [
    "collected",
    "error",
    "placed",
    "started",
    "terrains",
    "viewed",
]
