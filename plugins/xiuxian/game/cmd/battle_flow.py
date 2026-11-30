"""主动开战的统一开场：表情 → 战斗 → 展示结算。

只适用于玩家命令立即开战的入口（探险、切磋接受、宗门战接受）；
托管、5 分钟单位、保底不在这里，战斗入口没有托管范围。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import TypeVar

from launch import logger
from launch.adapter import ReplyTarget
from plugins.xiuxian.game.paths import current
from message import Header

from .message_dispatch import (
    build_player_markdown,
    player_header,
    send_player_message,
)
from .system_dispatch import send_system_message

T = TypeVar("T")


async def run_active_battle(
    *,
    sticker: str,
    game_user_id: str,
    exit_key: str,
    action: Callable[[], Awaitable[T]],
    page: Callable[[T], Mapping[str, object]],
    request_id: object,
    target: ReplyTarget,
) -> T:
    """发开场表情，执行战斗，发主动展示页。

    表情失败不阻断战斗；战斗异常由调用方转成现有错误页。
    """

    try:
        await send_player_message(
            build_player_markdown(
                {"图片": current().static_dir / sticker.removeprefix("static/")},
                "活动-开场", Header(enabled=False),
            ),
            request_id=request_id,
        )
    except Exception:  # noqa: BLE001 - 表情失败不挡战斗
        logger.exception("战斗开场表情发送失败 请求={}", request_id)

    result = await action()
    header = await player_header(game_user_id)
    reply_request_id = f"{request_id}:开战"
    try:
        sent = await send_system_message(
            build_player_markdown(page(result), exit_key, header),
            target,
            header=header,
            request_id=reply_request_id,
            proactive=False,
        )
    except Exception:
        logger.exception("战斗结算回复异常 请求={} 回复请求={} 出口={}", request_id, reply_request_id, exit_key)
        raise
    if sent is False:
        logger.warning("战斗结算回复未受理 请求={} 回复请求={} 出口={}", request_id, reply_request_id, exit_key)
    return result


__all__ = ["run_active_battle"]
