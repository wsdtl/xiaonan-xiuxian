"""公开地图命令与只读地图页面。"""

from __future__ import annotations

from plugins.xiuxian.game.web.pages import public_page_url
from message import SendAction
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services

from ...command import GameCommand
from ...actions import navigation_button_label
from ...message_dispatch import send_player_markdown
from .md_reply import location_links
from .site import router


@GameCommand.command(
    cmd="地图",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "查看与工具",
            "usage": ("地图", "地图 州名"),
            "order": 11,
        
            "text": "只读展示,不改变人物位置或世界状态"},
    },
)
async def show_world_map(message: str) -> None:
    services = current_game_services()
    overview = services.features.ditu.overview()
    open_map = SendAction("world_map.open", navigation_button_label("地图"), public_page_url("world_map"), behavior="link")
    region_names = tuple(region.name for region in overview.regions)
    query = " ".join(str(message or "").split())
    if query:
        region = next((region for region in overview.regions if region.name == query), None)
        if region is None:
            values = {
                "州名": markdown_literal(query),
                "已找到州": False,
                "区域列表": location_links(region_names),
            }
            actions = (open_map,)
        else:
            values = {
                "州名": markdown_literal(region.name),
                "已找到州": True,
                "地点列表": location_links(region.locations),
            }
            actions = (
                SendAction("world_map.back", navigation_button_label("全部区域"), "地图", style="secondary"),
                open_map,
            )
        await send_player_markdown(
            {**values, "地图动作": actions},
            exit_key="地图-州",
            use_exit_fallback=True,
        )
        return

    await send_player_markdown(
        {
            "宽度": overview.width,
            "高度": overview.height,
            "区域数量": overview.region_count,
            "地点数量": overview.location_count,
            "道路数量": overview.road_count,
            "区域列表": location_links(region_names),
            "地图动作": (open_map,),
        },
        exit_key="地图-总览",
        use_exit_fallback=True,
    )


__all__ = ["router"]
