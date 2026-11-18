"""当前同行道侣培养通用命令。"""

from __future__ import annotations

from game.app import current_game_services
from game.features.daolv_peiyang import (
    CompanionBreakthroughRequest,
    CompanionCultivationConflictError,
    CompanionCultivationFeatureError,
)
from game.features.daolv_shiyong import DaolvShiyongError

from ...command import GameCommand
from ...use_reply import law, medicine
from . import reply
from ...reply_composer import send_game_reply
from launch.adapter import MessageContext
from typing import Any


@GameCommand.command(
    cmd="道侣突破",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "summary": "为当前同行道侣独立突破，可选服用突破丹",
            "usage": (
                "道侣突破",
                "道侣突破 小还丹",
                "道侣突破 丹药编号或名称",
            ),
            "side_effect": "不指定丹药不消耗物品；指定时消耗共享纳戒中最低品级的一枚对应突破丹并获得永久属性；须当前同行道侣已满级且该境界还没突破过",
            "order": 60,
        },
    },
)
async def breakthrough_companion(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.daolv_peiyang
    try:
        result = await feature.breakthrough(
            CompanionBreakthroughRequest(
                game_user_id, message_context.request_id, message.strip()
            )
        )
        await send_game_reply(
            reply.breakthrough(feature, result),
            title=f"道侣突破 {result .medicine_name }",
        )
    except (CompanionCultivationFeatureError, CompanionCultivationConflictError) as exc:
        # 与人物突破同款：名字写错时把本境界的候选丹一并端出来。
        try:
            offer = await feature.breakthrough_offer(game_user_id)
        except (CompanionCultivationFeatureError, CompanionCultivationConflictError):
            offer = None
        await send_game_reply(
            reply.error(feature, str(exc), feature.format_actions(), offer),
            title="道侣突破",
        )


@GameCommand.command(
    cmd="道侣使用",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "修行",
            "summary": "把丹药或器律用于当前同行道侣",
            "usage": ("道侣使用 小还丹", "道侣使用 青苔石乳 2"),
            "side_effect": "恢复丹/战丹从共享纳戒消耗；器律覆入道侣武器孔位",
            "order": 72,
        },
    },
)
async def use_on_companion(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.daolv_shiyong
    services = current_game_services()
    try:
        result = await feature.use(game_user_id, message_context.request_id, message)
        if result.kind == "medicine":
            document = medicine(services.features.fudan, result.medicine)
        elif result.kind == "law":
            document = law(services.features.daolv_peiyang, result.law)
        else:
            document = reply.use_redirect(feature, result)
        await send_game_reply(document, title="道侣使用")
    except DaolvShiyongError as exc:
        await send_game_reply(reply.use_error(feature, str(exc)), title="道侣使用")


__all__ = []
