from __future__ import annotations

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.butian import ButianConflictError, ButianError

from ...command import GameCommand
from . import reply
from .site import router
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext
from message.md_templates import markdown_literal


@GameCommand.command(
    cmd="补天",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "地表",
        "help": {
            "category": "特殊地点",
            "usage": ("补天 人物 炼气 聚血丹", "补天 道侣 炼气 聚血丹"),
            "order": 71,
        
            "text": "消耗九霄补天丹并记录补正来源"},
    },
)
async def correct_breakthrough(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.butian
    try:
        result = await feature.apply_from_text(
            game_user_id, message_context.request_id, message
        )
    except Exception as exc:
        from plugins.xiuxian.game.features.butian.failures import MendFailure, MendUnknown

        failure = exc if isinstance(exc, MendFailure) else MendUnknown()
        if isinstance(failure, MendUnknown):
            logger.exception("补天失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="补天-失败",
        )
        return
    await send_player_markdown(reply.result_values(result), exit_key="补天-成功")


__all__ = ["router"]
