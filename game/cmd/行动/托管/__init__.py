"""玩家托管命令。"""

from __future__ import annotations

from game.app import current_game_services
from game.features.tuoguan import HostingFeatureError

from ...command import GameCommand
from . import reply, runtime as runtime
from ...reply_composer import send_game_reply
from launch.adapter import MessageContext
from typing import Any


@GameCommand.command(
    cmd="托管",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "summary": "查看托管状态或按自定义活动顺序托管当前同行",
            "usage": ("托管", "托管 探险 闭关", "托管 采药 采矿"),
            "side_effect": "队长或宗主统一托管当前同行；每项活动固定执行三十分钟，最多同时托管 6 项，单次最长 24 小时",
            "order": 42,
        },
    },
)
async def hosting_command(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.tuoguan
    try:
        activities = tuple(str(message or "").split())
        value = (
            await feature.start(game_user_id, message_context.request_id, activities)
            if activities
            else await feature.current(game_user_id)
        )
        if value.action == "开启" and value.session is not None:
            runtime.schedule_plan(value.session)
        await send_game_reply(reply.result(feature.copy(), value))
    except HostingFeatureError as exc:
        await send_game_reply(
            reply.error(feature.copy(), exc.code, feature.format_actions())
        )


@GameCommand.fullmatch(
    cmd="继续托管",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "summary": "由原队长或宗主恢复暂停的托管计划",
            "usage": ("继续托管",),
            "side_effect": "从暂停的当前步骤重新执行，不跳过失败活动",
            "order": 43,
        },
    },
)
async def resume_hosting(
    game_user_id: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.tuoguan
    try:
        value = await feature.resume(game_user_id, message_context.request_id)
        if value.session is not None:
            runtime.schedule_plan(value.session)
        await send_game_reply(reply.result(feature.copy(), value))
    except HostingFeatureError as exc:
        await send_game_reply(
            reply.error(feature.copy(), exc.code, feature.format_actions())
        )


@GameCommand.fullmatch(
    cmd=("取消托管", "结束托管"),
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "summary": "结束本人或当前同行的托管",
            "usage": ("取消托管",),
            "side_effect": "单人恢复自主；领队会统一取消当前托管会话",
            "order": 44,
        },
    },
)
async def cancel_hosting(
    game_user_id: str, message_context: MessageContext, manager: Any
) -> None:
    feature = current_game_services().features.tuoguan
    try:
        value = await feature.cancel(game_user_id, message_context.request_id)
        if value.session is not None:
            runtime.cancel_plan(value.session.session_id)
        await send_game_reply(reply.result(feature.copy(), value))
    except HostingFeatureError as exc:
        await send_game_reply(
            reply.error(feature.copy(), exc.code, feature.format_actions())
        )


__all__ = []
