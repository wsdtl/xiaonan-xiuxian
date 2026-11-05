"""网页资源开关：公开/关闭网页对玩家数据的读取。"""

from __future__ import annotations

from game.app import current_game_services
from game.features.wangye import WangyeConflictError, WangyeError

from ...command import GameCommand
from . import reply
from ...reply_composer import send_game_reply
from launch.adapter import MessageContext
from typing import Any


async def _set_web_public(game_user_id: str, request_id: str, enabled: bool) -> None:
    feature = current_game_services().features.wangye
    try:
        await feature.set_public(game_user_id, request_id, enabled)
        await send_game_reply(reply.notice(feature, enabled))
    except (WangyeError, WangyeConflictError) as exc:
        await send_game_reply(reply.error(feature, str(exc)))


@GameCommand.fullmatch(
    cmd="网页资源公开",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "summary": "打开网页读取开关：网页可以直接读你的数据，你也能在这些网页里挑自己",
            "usage": ("网页资源公开",),
            "side_effect": "只改一个开关，不动任何资产",
            "order": 82,
        },
    },
    allow_long=True,
)
async def web_public_on(
    game_user_id: str, message_context: MessageContext, manager: Any
) -> None:
    await _set_web_public(game_user_id, message_context.request_id, True)


@GameCommand.fullmatch(
    cmd="网页资源关闭",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "summary": "关闭网页读取开关：网页不再读你的数据，这些页面里也不会有你",
            "usage": ("网页资源关闭",),
            "side_effect": "只改一个开关，不动任何资产",
            "order": 83,
        },
    },
    allow_long=True,
)
async def web_public_off(
    game_user_id: str, message_context: MessageContext, manager: Any
) -> None:
    await _set_web_public(game_user_id, message_context.request_id, False)


@GameCommand.fullmatch(
    cmd="网页工具",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "summary": "列出全部网页工具与全局公开开关",
            "usage": ("网页工具",),
            "side_effect": "只读；开关由网页资源公开/关闭修改",
            "order": 84,
        },
    },
    allow_long=True,
)
async def web_tools(
    game_user_id: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.wangye
    enabled = await feature.is_public(game_user_id)
    await send_game_reply(reply.tool_list(feature, enabled))


__all__ = []
