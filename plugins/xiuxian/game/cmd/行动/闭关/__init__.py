"""闭关：玩家侧只保留「闭关」「出关」两条命令。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.biguan import (
    RetreatFeature, RetreatFeatureError, RetreatStarted,
)
from plugins.xiuxian.game.features.panel import ResourcePanel
from launch import logger
from launch.adapter import MessageContext, ReplyTarget
from plugins.xiuxian.game.paths import current
from message import Header
from message.md_templates import markdown_literal

from ...access_guard import is_hosting
from ...command import GameCommand
from ...message_dispatch import (
    build_player_markdown,
    send_player_message,
    send_player_markdown,
)
from ...system_dispatch import send_system_message
from ..timing import wait_until
from . import reply
from plugins.xiuxian.game.features.biguan.failures import RetreatFailure, RetreatUnknown

#: 主动闭关的开场表情：占位图，换图只改这一个路径。
STICKER = "static/images/active/闭关.png"
#: 到点推送用的后台任务；持有强引用，避免被 GC 提前回收。
_TASKS: set[asyncio.Task] = set()


def _active_ends_at(started: RetreatStarted) -> datetime:
    """主动闭关的到点时刻：开始时间 + 主动秒数，不是 3000 秒总时长。"""

    return started.started_at + timedelta(seconds=started.active_seconds)


async def _push_settlement(
    feature: RetreatFeature,
    resources: ResourcePanel,
    game_user_id: str,
    request_id: str,
    target: ReplyTarget,
    ends_at: datetime,
    session_id: str,
) -> None:
    """到点结算并主动推送总结；进程重启丢掉任务时，玩家再发命令仍可手动出关。"""

    try:
        await wait_until(ends_at)
        settlement = await feature.settle(
            game_user_id,
            f"{request_id}:到点",
            now=ends_at,
            expected_session_id=session_id,
        )
        document = build_player_markdown(
            reply.settlement_values(feature, settlement, resources),
            "闭关-出关",
            Header(enabled=False),
        )
        await send_system_message(
            document,
            target,
            request_id=f"{request_id}:到点",
            proactive=True,
        )
    except Exception as error:  # noqa: BLE001 - 推送失败不拖垮命令
        logger.opt(exception=error).warning("闭关到点结算或推送失败")


def _schedule(
    feature: RetreatFeature,
    resources: ResourcePanel,
    game_user_id: str,
    request_id: str,
    target: ReplyTarget,
    ends_at: datetime,
    session_id: str,
) -> None:
    task = asyncio.create_task(
        _push_settlement(
            feature, resources, game_user_id, request_id, target, ends_at, session_id
        )
    )
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)


async def _render(
    game_user_id: str, message_context: MessageContext, *, exiting: bool
) -> None:
    services = current_game_services()
    feature = services.features.biguan
    resources = feature.resources()
    hosting = await is_hosting(game_user_id)
    try:
        request_id = message_context.request_id
        if exiting:
            entry = await feature.exit(game_user_id, request_id)
        elif hosting and not await services.core.hosting.authorize_execution(
            game_user_id=game_user_id, request_id=request_id, activity="闭关", phase="start",
        ):
            entry = await feature.progress_or_replay(game_user_id, request_id)
        else:
            entry = await feature.enter_bare(game_user_id, request_id)
    except RetreatFeatureError as exc:
        failure = exc if isinstance(exc, RetreatFailure) else RetreatUnknown()
        if isinstance(failure, RetreatUnknown):
            logger.exception("闭关操作失败: 用户 {} 请求 {}", game_user_id, request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="闭关-失败",
        )
        return
    if entry.kind == "started" and entry.started is not None:
        if hosting:
            # 托管由 runtime 到点发「出关」：不发表情/倒计时，也不起 timer。
            await send_player_markdown(
                reply.started_values(entry.started, hosting=hosting),
                exit_key="闭关-开始",
            )
            return
        # 主动触发：先甩表情，再发 5 分钟倒计时；到点主动推结算页。
        try:
            try:
                await send_player_message(
                    build_player_markdown(
                        {"图片": current().static_dir / STICKER.removeprefix("static/")},
                        "活动-开场", Header(enabled=False),
                    )
                )
            except Exception:  # noqa: BLE001 - 图片失败不挡倒计时与到点推送
                logger.exception("闭关开场图片发送失败")
            minutes, seconds = divmod(entry.started.active_seconds, 60)
            await send_player_markdown(
                {"分钟": minutes, "秒": seconds},
                exit_key="闭关-倒计时",
                header=Header(enabled=False),
            )
        finally:
            _schedule(
                feature,
                resources,
                game_user_id,
                message_context.request_id,
                message_context.reply_target,
                _active_ends_at(entry.started),
                entry.started.session_id,
            )
    elif entry.kind == "progress" and entry.progress is not None:
        values = reply.progress_values(feature, entry.progress, hosting=hosting)
        await send_player_markdown(
            values,
            exit_key="闭关-进行中",
        )
    elif entry.kind == "settlement" and entry.settlement is not None:
        await send_player_markdown(
            reply.settlement_values(feature, entry.settlement, resources),
            exit_key="闭关-出关",
        )


@GameCommand.fullmatch(
    cmd="闭关",
    metadata={
        "hosting": {"activity": "闭关", "phase": "start"},
        "scope": "专属",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("闭关",),
            "order": 33,
        
            "text": "空闲时开始;进行中只查看进度;已出关后再发开新一轮"},
    },
)
async def retreat(game_user_id: str, message_context: MessageContext) -> None:
    await _render(game_user_id, message_context, exiting=False)


@GameCommand.fullmatch(
    cmd="出关",
    metadata={
        "hosting": {"activity": "闭关", "phase": "end"},
        "scope": "专属",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("出关",),
            "order": 34,
        
            "text": "立即结算当前进行中的闭关;已结束后不重放旧总结"},
    },
)
async def leave_retreat(game_user_id: str, message_context: MessageContext) -> None:
    await _render(game_user_id, message_context, exiting=True)


__all__ = []
