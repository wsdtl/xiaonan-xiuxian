"""探险：玩家侧只保留「探险」与「结束探险」。"""

from __future__ import annotations

from dataclasses import replace

from launch import logger
from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.tanxian import (
    ExplorationFeature,
    ExplorationFeatureError,
    ExplorationSettlement,
    ExplorationStarted,
)
from plugins.xiuxian.game.features.tanxian import ExplorationUnknown

from ...access_guard import is_hosting
from ...battle_flow import run_active_battle
from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from . import reply

#: 主动触发的开场表情：占位图，换图只改这一个路径。
STICKER = "static/images/active/探险.png"


async def _render(
    game_user_id: str, message_context: MessageContext, *, exiting: bool,
    tier: str | None = None,
) -> None:
    services = current_game_services()
    feature = services.features.tanxian
    # 托管只发开始页：不发表情，也不替它结算（结束那一步由托管自己发命令）。
    hosting = False if exiting else await is_hosting(game_user_id)
    request_id = message_context.request_id
    try:
        if exiting:
            entry = await feature.exit(game_user_id, request_id)
        elif hosting and not await services.features.tuoguan.authorize_execution(
            game_user_id=game_user_id, request_id=request_id, activity="探险", phase="start",
        ):
            entry = await feature.progress_or_replay(game_user_id, request_id)
        else:
            entry = await feature.enter_bare(
                game_user_id, request_id, single_battle=not hosting, tier=tier,
            )
    except ExplorationFeatureError as exc:
        await _send_failure(exc, game_user_id, request_id)
        return
    if entry.kind == "started" and entry.started is not None:
        if hosting:
            await send_player_markdown(
                reply.started_values(entry.started), exit_key="探险-开始", request_id=request_id,
            )
            return
        try:
            await _settle_active_exploration(feature, entry.started, game_user_id, message_context)
        except ExplorationFeatureError as exc:
            await _send_failure(exc, game_user_id, request_id)
    elif entry.kind == "progress" and entry.progress is not None:
        values = reply.progress_values(entry.progress, hosting=hosting)
        await send_player_markdown(
            values,
            exit_key="探险-进行中",
            request_id=request_id,
        )
    elif entry.kind == "settlement" and entry.settlement is not None:
        await send_player_markdown(
            reply.settlement_values(feature, entry.settlement, feature.resources()),
            exit_key="探险-结束",
            request_id=request_id,
        )


async def _settle_active_exploration(
    feature: ExplorationFeature,
    started: ExplorationStarted,
    game_user_id: str,
    context: MessageContext,
) -> None:
    request_id = context.request_id
    settlement_request_id = f"{request_id}:立即"

    async def settle() -> ExplorationSettlement:
        return await feature.settle(
            game_user_id,
            settlement_request_id,
            battle_count=1,
            expected_session_id=started.session_id,
        )

    def page(settlement: ExplorationSettlement) -> dict[str, object]:
        # 主动探险按已完成的场数显示本次总场数。
        if settlement.early:
            settlement = replace(
                settlement,
                total_battles=settlement.battle_count,
                early=False,
                remaining_battles=0,
            )
        return reply.settlement_values(feature, settlement, feature.resources())

    logger.info(
        "主动探险 请求={} 结算请求={} 回复请求={} 探险={}",
        request_id, settlement_request_id, f"{request_id}:开战", started.session_id,
    )
    await run_active_battle(
        sticker=STICKER,
        game_user_id=game_user_id,
        exit_key="探险-结束",
        action=settle,
        page=page,
        request_id=request_id,
        target=context.reply_target,
    )


async def _send_failure(error: ExplorationFeatureError, game_user_id: str, request_id: str) -> None:
    if isinstance(error, ExplorationUnknown):
        logger.exception("探险操作失败: 用户 {} 请求 {}", game_user_id, request_id)
    await send_player_markdown(reply.failure_values(error), exit_key="探险-失败", request_id=request_id)


@GameCommand.command(
    cmd="探险",
    metadata={
        "hosting": {"activity": "探险", "phase": "start"},
        "scope": "专属",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("探险", "探险 登堂", "探险 入微", "探险 圆融", "探险 镇域", "探险 天灾"),
            "order": 30,

            "text": "空闲时开始;可带阶级指定难度,缺省为登堂;进行中只查看进度;已结束后再发开新一轮"},
    },
)
async def exploration(game_user_id: str, message: str, message_context: MessageContext) -> None:
    tier = str(message or "").strip() or None
    await _render(game_user_id, message_context, exiting=False, tier=tier)


@GameCommand.fullmatch(
    cmd=("结束探险", "探险结束"),
    priority=200,
    metadata={
        "hosting": {"activity": "探险", "phase": "end"},
        "scope": "专属",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "usage": ("结束探险",),
            "order": 31,

            "text": "立即结算当前进行中的探险;已结束后不重放旧总结"},
    },
)
async def end_exploration(game_user_id: str, message_context: MessageContext) -> None:
    await _render(game_user_id, message_context, exiting=True)


__all__ = []
