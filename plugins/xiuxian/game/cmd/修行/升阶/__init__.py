"""通用升阶命令。"""

from __future__ import annotations


from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.shengjie import ShengjieError

from ...command import GameCommand
from .md_reply import error_values, plan_values, upgraded_values
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="升阶",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "usage": (
                "升阶 黄品岩露黄精 圣品",
                "升阶 黄品岩露黄精 天品 3",
            ),
            "order": 70,
        
            "text": "消耗目标品级灵石,改变物品品级"},
    },
)
async def upgrade(
    game_user_id: str,
    message: str,
    message_context: MessageContext,
) -> None:
    feature = current_game_services().features.shengjie
    try:
        value = await feature.enter_upgrade(
            game_user_id, message_context.request_id, message
        )
    except ShengjieError as exc:
        await send_player_markdown(error_values(exc), exit_key="升阶-失败")
        return
    await send_player_markdown(upgraded_values(value), exit_key="升阶-成功")


@GameCommand.command(
    cmd=("升阶方案",),
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "修行",
            "usage": (
                "升阶方案 炼丹 一息续命丹 3",
                "升阶方案 炼器 无归劫锋",
                "升阶方案 炼阵 黄品叠翠盘根阵",
                "升阶方案 灵植 天品 2",
                "升阶方案 兽宝 澄波闻灵骨 天品 1",
            ),
            "order": 71,
        
            "text": "只读,不消耗材料与灵石"},
    },
)
async def plan(
    game_user_id: str,
    message: str,
) -> None:
    feature = current_game_services().features.shengjie
    try:
        value = await feature.enter_plan(game_user_id, message)
    except ShengjieError as exc:
        await send_player_markdown(error_values(exc), exit_key="升阶方案-失败")
        return
    await send_player_markdown(plan_values(value), exit_key="升阶方案-页面")


__all__ = []
