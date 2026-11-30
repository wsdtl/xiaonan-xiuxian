"""位置与附近对象二级组件命令。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError

from ...actions import position_actions
from ...command import GameCommand
from .md_reply import cultivators_values, current_position_values, locations_values, overview_values
from ...message_dispatch import send_player_markdown


@GameCommand.fullmatch(
    cmd="位置",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("位置",),
            "order": 21,
        
            "text": "只查看,不会改变人物状态"},
    },
)
async def show_position(game_user_id: str) -> None:
    feature = current_game_services().features.weizhi
    try:
        result = await feature.current(game_user_id)
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
        return
    await send_player_markdown(
        current_position_values(result),
        exit_key="位置-页面",
        actions=position_actions(feature.position_actions(result.location)),
        use_exit_fallback=True,
    )


@GameCommand.command(
    cmd="附近",
    metadata={
        "scope": "通用",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "查看与工具",
            "usage": ("附近", "附近 地点", "附近 修士"),
            "order": 30,
        
            "text": "只查看,不会改变人物状态"},
    },
)
async def show_nearby(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.weizhi
    try:
        entry = await feature.nearby_enter(game_user_id, message)
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
        return
    if entry.kind == "overview" and entry.overview is not None:
        await send_player_markdown(
            {**overview_values(entry.overview), "位置动作": position_actions(
                feature.nearby_overview_actions(
                    entry.overview.locations, surface=entry.overview.current.space_type == "地表"
                )
            )},
            exit_key="附近-总览",
            use_exit_fallback=True,
        )
    elif entry.kind == "locations" and entry.locations is not None:
        await send_player_markdown(
            {**locations_values(entry.locations), "位置动作": position_actions(feature.nearby_location_actions(entry.locations.values))},
            exit_key="附近-地点",
            use_exit_fallback=True,
        )
    elif entry.kind == "cultivators" and entry.cultivators is not None:
        await send_player_markdown(
            {**cultivators_values(entry.cultivators), "位置动作": position_actions(
                feature.nearby_cultivator_actions(
                    surface=entry.cultivators.space_type == "地表",
                )
            )},
            exit_key="附近-修士",
            use_exit_fallback=True,
        )
    else:
        await send_player_markdown(
            {},
            exit_key="附近-格式错误",
        )


__all__ = []
