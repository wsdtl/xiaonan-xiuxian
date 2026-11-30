"""玩家通用切磋命令。"""

from __future__ import annotations


from launch import logger
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.qiecuo import DuelError, DuelStartCommand

from ...battle_flow import run_active_battle
from ...command import GameCommand
from message import ActionCall
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext
from . import reply

#: 主动开战的占位表情：换图只改这一个路径。
STICKER = "static/images/active/切磋.png"
def _invitation_calls() -> dict[str, ActionCall]:
    return {
        f"duel.{action}": ActionCall(f"duel.{action}", command, style=style)
        for action, command, style in (
            ("accept", "切磋 接受", "primary"),
            ("reject", "切磋 拒绝", "secondary"),
            ("withdraw", "切磋 撤回", "secondary"),
        )
    }


async def _send_failure(error: Exception, request_id: str) -> None:
    from plugins.xiuxian.game.features.qiecuo import DuelFailure, DuelUnknown

    failure = error if isinstance(error, DuelFailure) else DuelUnknown()
    if isinstance(failure, DuelUnknown):
        logger.opt(exception=error).error("切磋请求异常，请求={}", request_id)
    await send_player_markdown({"原因": failure.text()}, exit_key="切磋-失败")


@GameCommand.command(
    cmd="切磋",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "战斗",
            "usage": (
                "切磋 云中鹤",
                "切磋 玩家编号",
                "切磋 接受",
                "切磋 拒绝",
                "切磋 撤回",
            ),
            "order": 80,
        
            "text": "发送切磋邀约(300 秒内有效,一个玩家同时只能有一条);接受后立即开战,不改变正式资源;目标名与[接受/拒绝/撤回]同名时请改用玩家编号"},
    },
)
async def start(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    action = str(message or "").strip()
    handler = {
        "接受": _accept,
        "拒绝": _reject,
        "撤回": _withdraw,
    }.get(action)
    if handler is not None:
        await handler(game_user_id, message_context)
        return
    feature = current_game_services().features.qiecuo
    try:
        target = await feature.resolve_target(game_user_id, action)
        target_name = await feature.target_name(target)
        value = await feature.start(
            DuelStartCommand(game_user_id, target, message_context.request_id)
        )
        target_leader_name = await feature.target_name(value.target_leader_user_id)
        challenger_name = await feature.target_name(game_user_id)
        await send_player_markdown(
            reply.challenge_values(value, target_name, target_leader_name, challenger_name),
            exit_key="切磋-邀约",
            calls=_invitation_calls(),
            use_exit_fallback=True,
        )
    except (DuelError, ValueError) as exc:
        await _send_failure(exc, message_context.request_id)


async def _accept(
    game_user_id: str, message_context: MessageContext
) -> None:
    """接受切磋：先表情，再真打，最后把结果页主动推回原会话。"""

    feature = current_game_services().features.qiecuo
    # 结果页要写双方名字，而名单只有接受之后才确定；先记在这里，page 同步取用。
    names: dict[str, str] = {}

    async def _fight():
        value = await feature.accept(game_user_id, message_context.request_id)
        names["challenger"] = await feature.target_name(value.user_participants[0])
        names["target"] = await feature.target_name(value.target_participants[0])
        return value

    def _page(value):
        return reply.result_values(value, names["challenger"], names["target"])

    try:
        await run_active_battle(
            sticker=STICKER,
            game_user_id=game_user_id,
            exit_key="切磋-接受",
            action=_fight,
            page=_page,
            request_id=message_context.request_id,
            target=message_context.reply_target,
        )
    except (DuelError, ValueError) as exc:
        await _send_failure(exc, message_context.request_id)


async def _reject(
    game_user_id: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.qiecuo
    try:
        await feature.reject(game_user_id, message_context.request_id)
        await send_player_markdown({}, exit_key="切磋-拒绝")
    except (DuelError, ValueError) as exc:
        await _send_failure(exc, message_context.request_id)


async def _withdraw(
    game_user_id: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.qiecuo
    try:
        await feature.withdraw(game_user_id, message_context.request_id)
        await send_player_markdown({}, exit_key="切磋-撤回")
    except (DuelError, ValueError) as exc:
        await _send_failure(exc, message_context.request_id)


__all__ = []
