"""铜雀台地点专属夺元命令。"""

from __future__ import annotations

from launch import logger
from message.md_templates import markdown_literal

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.tongquetai import (
    TongquetaiConflictError,
    TongquetaiError,
    TongquetaiRequest,
)
from launch.adapter import MessageContext

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from .md_reply import preview_actions, preview_values, settlement_values
from plugins.xiuxian.game.features.tongquetai.failures import SeizeFailure, SeizeUnknown
from .site import router


@GameCommand.command(
    cmd="夺元",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "地表",
        "help": {
            "category": "特殊地点",
            "usage": ("夺元", "夺元 护契", "夺元 离契"),
            "order": 60,
        
            "text": "护契消耗守真定契丹;离契使好感归零并解除同行"},
    },
)
async def transfer_cultivation(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.tongquetai
    mode = str(message or "").strip()
    try:
        if not mode:
            value = await feature.preview(game_user_id)
            await send_player_markdown(
                {**preview_values(value), "夺元模式": preview_actions(feature, value)},
                exit_key="夺元-预览",
            )
            return
        value = await feature.settle(
            TongquetaiRequest(game_user_id, message_context.request_id, mode)
        )
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
        return
    except (SeizeFailure, TongquetaiError, TongquetaiConflictError) as exc:
        if isinstance(exc, SeizeFailure):
            failure = exc
        else:
            logger.exception("夺元失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
            failure = SeizeUnknown()
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="夺元-失败",
        )
        return
    await send_player_markdown(settlement_values(value), exit_key="夺元-结算")


__all__ = ["router"]
