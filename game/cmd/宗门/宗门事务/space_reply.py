"""宗门芥子空间的广场与进出回执。"""

from __future__ import annotations

from message import DocumentMessage, M

from ...actions import message_actions


def plaza(feature: object, view: object) -> DocumentMessage:
    builder = (
        M.document()
        .section(feature.text("标题"), icon="game.pin")
        .line(feature.text("广场").format(view.sect_name))
        .line(feature.text("说明"))
        .section("建筑", icon="game.box")
    )
    for index, building in enumerate(view.buildings, start=1):
        builder.item(index, M.command(building.name, building.command))
    builder.section("通用入口", icon="game.pin")
    builder.line("、".join(view.general_commands))
    return builder.actions(message_actions(feature.actions())).build()


def entered(feature: object, result: object) -> DocumentMessage:
    text = feature.text("进入").format(
        "你", result.place_name, result.sect_name
    )
    builder = (
        M.document()
        .section(feature.text("标题"), icon="game.pin")
        .line(text)
        .line(feature.text("进入广场").format(result.sect_name))
    )
    if result.kicked:
        builder.line(M.status(f"未能进入：{len(result.kicked)} 人", tone="warning"))
    return builder.actions(message_actions(feature.actions())).build()


def left(feature: object, result: object) -> DocumentMessage:
    return (
        M.document()
        .section(feature.text("标题"), icon="game.pin")
        .line(feature.text("离开").format(result.place_name))
        .build()
    )


__all__ = ["entered", "left", "plaza"]
