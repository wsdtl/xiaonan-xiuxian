"""行路命令回复构造。"""

from __future__ import annotations

from game.features.xinglu import LocationView

from game.features.xinglu import TravelResult
from message import Action, DocumentMessage, M

from ...actions import CommandAction, message_actions


def missing_destination() -> DocumentMessage:
    return (
        M.document()
        .section("行路", icon="game.compass")
        .line(M.status("缺少地点", tone="warning"))
        .line(
            M.command("去 地点名", "去 "),
            "  或  ",
            M.command("去 x y", "去 "),
        )
        .actions(
            (Action("map.open", "查看全境地图", "地图", behavior="callback"),)
        )
        .build()
    )


def query_error(message: str) -> DocumentMessage:
    return (
        M.document()
        .section("行路", icon="game.compass")
        .line(M.status("无法抵达", tone="danger"), " ", message)
        .actions(
            (Action("map.open", "查看全境地图", "地图", behavior="callback"),)
        )
        .build()
    )


def conflict() -> DocumentMessage:
    return (
        M.document()
        .section("行路", icon="game.pin_doc")
        .line(M.status("位置变化", tone="warning"))
        .small("本次行路没有覆盖新的落脚处，请重新查看人物。")
        .build()
    )


def success(
    result: TravelResult,
    actions: tuple[CommandAction, ...],
    unit: str,
) -> DocumentMessage:
    plan = result.plan
    destination = plan.destination
    reply = (
        M.document()

        .inline_section("行路", M.status("已抵达", tone="positive"), icon="game.success")
        .section(f"行路 · {plan.travel_method}", icon="game.compass")
    )
    for line in plan.narrative:
        reply.line(line)
    reply.section("位置", icon="game.map")
    reply.field("地点", _location_name(destination))
    reply.row(("区域", destination.region), ("地形", destination.terrain))
    reply.row(
        ("坐标", f"{destination.xy[0]}, {destination.xy[1]}"),
        ("海拔", f"{destination.altitude}{unit}"),
    )
    return reply.actions(message_actions(actions)).build()


def _location_name(location: LocationView) -> str:
    if location.location_name:
        return location.location_name
    return f"{location.region}·{location.terrain}（{location.xy[0]}, {location.xy[1]}）"


__all__ = ["conflict", "missing_destination", "query_error", "success"]
