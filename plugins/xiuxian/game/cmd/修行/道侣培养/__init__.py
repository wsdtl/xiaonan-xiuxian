"""当前同行道侣培养通用命令。"""

from __future__ import annotations

from launch import logger
from message import SendAction

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.daolv_peiyang import (
    CompanionBreakthroughRequest,
    CompanionCultivationConflictError,
    CompanionCultivationFeatureError,
)
from plugins.xiuxian.game.features.daolv_shiyong import DaolvShiyongError

from ...command import GameCommand
from ...use_reply import completed_values, redirect_label
from plugins.xiuxian.game.features.peiyang_failures import BreakthroughFailure
from ...breakthrough_reply import send_rejection, success_values
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="道侣突破",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "usage": (
                "道侣突破",
                "道侣突破 聚血丹",
                "道侣突破 丹药编号或名称",
            ),
            "order": 60,
        
            "text": "不指定丹药不消耗物品;指定时消耗共享纳戒中最低品级的一枚对应突破丹并获得永久属性;须当前同行道侣已满级且该境界还没突破过"},
    },
)
async def breakthrough_companion(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.daolv_peiyang
    try:
        result = await feature.breakthrough(
            CompanionBreakthroughRequest(
                game_user_id, message_context.request_id, message.strip()
            )
        )
        await send_player_markdown(
            success_values(result),
            exit_key="道侣突破-成功",
        )
    except (BreakthroughFailure, CompanionCultivationFeatureError, CompanionCultivationConflictError) as exc:
        try:
            offer = await feature.breakthrough_offer(game_user_id)
        except (BreakthroughFailure, CompanionCultivationFeatureError, CompanionCultivationConflictError):
            offer = None
        await send_rejection("道侣突破", exc, game_user_id, message_context.request_id, offer)


@GameCommand.command(
    cmd="道侣使用",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "usage": ("道侣使用 小还丹", "道侣使用 青苔石乳 2"),
            "order": 72,
        
            "text": "恢复丹/战丹从共享纳戒消耗;器律覆入道侣武器孔位"},
    },
)
async def use_on_companion(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.daolv_shiyong
    try:
        result = await feature.use(game_user_id, message_context.request_id, message)
        if result.kind in {"medicine", "law"}:
            await send_player_markdown(
                completed_values(result.medicine if result.kind == "medicine" else result.law),
                exit_key="道侣使用-成功",
            )
        else:
            await send_player_markdown(
                {},
                exit_key="道侣使用-跳转",
                actions=tuple(
                    SendAction(f"daolv-use-{index}", redirect_label(command, short_help=True), command)
                    for index, command in enumerate(result.commands, start=1)
                ),
                use_exit_fallback=True,
            )
    except DaolvShiyongError as exc:
        from plugins.xiuxian.game.features.daolv_shiyong.failures import CompanionUseFailure, CompanionUseUnknown

        failure = exc if isinstance(exc, CompanionUseFailure) else CompanionUseUnknown()
        if isinstance(failure, CompanionUseUnknown):
            logger.exception("道侣使用失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="道侣使用-失败",
        )


__all__ = []
