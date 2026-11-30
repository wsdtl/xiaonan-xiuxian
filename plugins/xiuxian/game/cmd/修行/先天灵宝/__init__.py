"""先天灵宝查看与执掌命令。"""

from __future__ import annotations

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.xiantian_lingbao import InnateTreasureFeatureError

from ...command import GameCommand
from . import md_reply
from .site import router
from ...message_dispatch import send_player_markdown


@GameCommand.command(
    cmd="先天灵宝",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "修行",
            "usage": ("先天灵宝", "先天灵宝 页码"),
            "order": 50,
        
            "text": "只读查询,不改变灵宝槽"},
    },
)
async def show_innate_treasures(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.xiantian_lingbao
    try:
        view = await feature.inspect_from_text(game_user_id, message)
        await send_player_markdown(
            {**md_reply.view_values(view), "灵宝条目": md_reply.catalog_actions(view, "先天灵宝")},
            exit_key="先天灵宝-页面",
        )
    except InnateTreasureFeatureError as exc:
        values = md_reply.failure_values(exc)
        if values["其他失败"]:
            logger.exception("先天灵宝查询失败: 用户 {}", game_user_id)
        await send_player_markdown(values, exit_key="先天灵宝-失败")


@GameCommand.command(
    cmd="灵宝谱",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "修行",
            "usage": ("灵宝谱", "灵宝谱 页码"),
            "order": 55,
        
            "text": "只读查询,不改变灵宝槽"},
    },
)
async def show_innate_treasure_catalog(message: str) -> None:
    feature = current_game_services().features.xiantian_lingbao
    try:
        view = await feature.catalog_from_text(message)
        await send_player_markdown(
            {**md_reply.catalog_values(view), "灵宝条目": md_reply.catalog_actions(view, "灵宝谱")},
            exit_key="灵宝谱-页面",
        )
    except InnateTreasureFeatureError as exc:
        values = md_reply.failure_values(exc)
        if values["其他失败"]:
            logger.exception("灵宝谱查询失败")
        await send_player_markdown(values, exit_key="灵宝谱-失败")


__all__ = ["router"]
