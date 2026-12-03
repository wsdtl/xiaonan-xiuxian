"""玩家托管命令。"""

from __future__ import annotations

from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.tuoguan import HostingFeatureError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from . import reply, runtime


@GameCommand.command(
    cmd="托管",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "usage": ("托管", "托管 探险 闭关", "托管 采药 采矿"),
            "order": 42,

            "text": "队长或宗主统一托管当前同行;每5分钟一个单位,按血气/神魂/精神与伤势自适应选择闭关,探险或采集,每批最多 10 个单位,最多托管 24 项,单次最长 24 小时"},
    },
)
async def hosting_command(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.tuoguan
    try:
        activities = tuple(str(message or "").split())
        if activities:
            value = await feature.start(game_user_id, message_context.request_id, activities)
            exit_key = "托管-开启"
        else:
            value = await feature.current(game_user_id)
            exit_key = "托管"
        if value.action == "开启" and value.session is not None:
            await runtime.schedule_active_plan(value.session)
        await send_player_markdown(
            reply.result_values(value, game_user_id),
            exit_key=exit_key,
        )
    except HostingFeatureError as exc:
        await send_player_markdown(
            reply.failure_values(exc),
            exit_key="托管-失败",
        )


@GameCommand.fullmatch(
    cmd="继续托管",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "usage": ("继续托管",),
            "order": 43,

            "text": "从暂停的当前步骤重新执行,不跳过失败活动"},
    },
)
async def resume_hosting(
    game_user_id: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.tuoguan
    try:
        value = await feature.resume(game_user_id, message_context.request_id)
        if value.session is not None:
            await runtime.schedule_active_plan(value.session)
        await send_player_markdown(
            reply.result_values(value, game_user_id),
            exit_key="继续托管-成功",
        )
    except HostingFeatureError as exc:
        await send_player_markdown(
            reply.failure_values(exc),
            exit_key="继续托管-失败",
        )


@GameCommand.fullmatch(
    cmd=("取消托管", "结束托管"),
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "行动",
            "usage": ("取消托管",),
            "order": 44,

            "text": "结束当前活动并恢复自主;领队会统一取消当前托管会话"},
    },
)
async def cancel_hosting(
    game_user_id: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.tuoguan
    try:
        await runtime.settle_before_cancel(game_user_id, message_context.request_id)
        value = await feature.cancel(game_user_id, message_context.request_id)
        if value.session is not None:
            runtime.cancel_plan(value.session.session_id)
        await send_player_markdown(
            reply.result_values(value, game_user_id),
            exit_key="取消托管-成功",
        )
    except HostingFeatureError as exc:
        await send_player_markdown(
            reply.failure_values(exc),
            exit_key="取消托管-失败",
        )


__all__ = []
