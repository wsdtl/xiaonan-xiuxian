"""个人炼制命令共用的失败回执。"""

from __future__ import annotations

from launch import logger
from launch.adapter import current_message_context
from plugins.xiuxian.game.core.asset import ItemRefError
from plugins.xiuxian.game.features.liandan import AlchemyFeatureError
from plugins.xiuxian.game.features.lianqi import ForgingFeatureError
from plugins.xiuxian.game.features.lianzhen import FormationCraftFeatureError

from ..message_dispatch import send_player_markdown


_CraftError = AlchemyFeatureError | ForgingFeatureError | FormationCraftFeatureError


async def send_craft_error(error: ValueError | _CraftError, *, command: str) -> None:
    if isinstance(error, _CraftError) and error.player_text:
        reason = error.text()
    elif isinstance(error, ItemRefError):
        reason = "物品写法有误,请核对名称,品级或编号."
    else:
        context = current_message_context()
        logger.exception(
            "个人炼制失败: 命令 {} 用户 {} 请求 {}", command,
            getattr(context, "game_user_id", ""), getattr(context, "request_id", ""),
        )
        reason = "暂时无法完成该操作,请稍后再试."
    await send_player_markdown({"原因": reason}, exit_key="炼制-失败")


__all__ = ["send_craft_error"]
