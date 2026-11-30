"""即时行路命令。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.xinglu import (
    TravelConflictError,
    TravelQueryError,
    TravelRequest,
)

from ...command import GameCommand
from ...actions import navigation_button_label, position_actions
from ...message_dispatch import send_player_markdown
from ...presentation import location_coordinates_values
from message import SendAction
from message.md_templates import markdown_literal
from launch import logger
from launch.adapter import MessageContext


def _map_actions() -> tuple[SendAction, ...]:
    return (SendAction("map.open", navigation_button_label("全境地图"), "地图"),)


@GameCommand.command(
    cmd=("去", "前往"),
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("去 地点名", "去 x y"),
            "order": 10,
        
            "text": "立即改变人物位置,不产生行路等待时间;跟随者不能发起"},
    },
)
async def travel(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    destination = str(message or "").strip()
    if not destination:
        await send_player_markdown(
            {}, exit_key="去-缺目标", actions=_map_actions(), use_exit_fallback=True,
        )
        return
    services = current_game_services()
    try:
        result = await services.features.xinglu.travel(
            TravelRequest(
                game_user_id=game_user_id,
                request_id=message_context.request_id,
                destination=destination,
            )
        )
    except TravelQueryError as exc:
        if exc.reason == "查询异常":
            logger.exception("行路查询失败，事件编号 {}", message_context.request_id)
        await send_player_markdown(
            _query_failure_values(exc), exit_key="去-未找到",
            actions=_map_actions(), use_exit_fallback=True,
        )
        return
    except TravelConflictError:
        await send_player_markdown({}, exit_key="去-冲突")
        return
    plan = result.plan
    destination = plan.destination
    narrative = plan.narrative
    await send_player_markdown(
        {
            **location_coordinates_values(destination, result.altitude_unit),
            "行路方式": markdown_literal(plan.travel_method),
            "起程": markdown_literal(narrative.departure),
            "途中": markdown_literal(narrative.en_route),
            "抵达": markdown_literal(narrative.arrival),
            "通行路段": [
                {
                    "有前项": index > 0,
                    "道路措辞": markdown_literal(passage.road),
                    "地形": markdown_literal(passage.terrain),
                    "方向": markdown_literal(passage.direction),
                }
                for index, passage in enumerate(narrative.passages)
            ],
            "还有路段": narrative.more_passages,
            "有经由地点": bool(narrative.via_locations),
            "经由地点": [
                {"名称": markdown_literal(name), "有前项": index > 0}
                for index, name in enumerate(narrative.via_locations)
            ],
            "还有地点": narrative.more_via_locations,
            "地势转折": markdown_literal(narrative.terrain_turn),
            "爬升措辞": markdown_literal(narrative.ascent_word),
            "海拔措辞": markdown_literal(narrative.altitude_word),
            "高地": plan.metrics.maximum_altitude_m > 0,
            "最高海拔": plan.metrics.maximum_altitude_m,
            "约数里程": narrative.rounded_distance,
        },
        exit_key="去-抵达",
        actions=position_actions(services.features.weizhi.position_actions(destination)),
        use_exit_fallback=True,
    )


def _query_failure_values(error: TravelQueryError) -> dict[str, object]:
    query = error.world_query
    xy = query.xy if query else None
    origin = query.origin_xy if query else None
    return {
        "坐标格式错误": error.reason == "坐标格式错误",
        "目的地格式错误": error.reason == "目的地格式错误",
        "未建档": error.reason == "未建档",
        "特殊空间": error.reason == "特殊空间",
        "已在目的地": error.reason == "已在目的地",
        "查询异常": error.reason == "查询异常",
        "地点不存在": error.reason == "地点不存在",
        "坐标越界": error.reason == "坐标越界",
        "路线不可达": error.reason == "路线不可达",
        "地点": markdown_literal(query.name) if query else "",
        "终点": {"横坐标": xy[0], "纵坐标": xy[1]} if xy is not None else {},
        "起点": {"横坐标": origin[0], "纵坐标": origin[1]} if origin is not None else {},
    }


__all__ = []
