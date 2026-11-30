"""生育与求子命令。"""

from __future__ import annotations

from launch import logger
from launch.adapter import MessageContext

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.hunpei import HunpeiError

from ...command import GameCommand
from . import input, reply
from ...message_dispatch import send_player_markdown


async def _send_failure(branch: str, error: HunpeiError, context: MessageContext) -> None:
    from plugins.xiuxian.game.features.hunpei.failures import BirthFailure, BirthUnknown

    failure = error if isinstance(error, BirthFailure) else BirthUnknown()
    if isinstance(failure, BirthUnknown):
        logger.exception("婚配操作失败: 用户 {} 请求 {}", context.game_user_id, context.request_id)
    await send_player_markdown(
        {"原因": failure.text()},
        exit_key=branch,
    )


@GameCommand.command(
    cmd="生育",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "地表",
        "help": {
            "category": "特殊地点",
            "usage": ("生育",),
            "order": 25,
        
            "text": "消耗生育丹并记本代胎次;新生儿入族谱,血脉按新生儿 DNA 匹配"},
    },
)
async def birth(game_user_id: str, message_context: MessageContext) -> None:
    services = current_game_services()
    feature = services.features.hunpei
    try:
        result = await feature.birth(game_user_id, message_context.request_id)
        await send_player_markdown(reply.born_values(result), exit_key="生育-成功")
    except HunpeiError as exc:
        await _send_failure("生育-失败", exc, message_context)


@GameCommand.command(
    cmd="求子",
    metadata={
        "scope": "专属",
        "guard_rule": "已创建",
        "help": {
            "category": "特殊地点",
            "usage": (
                "求子 玩家名",
                "求子 待办",
                "求子 同意 [编号]",
                "求子 拒绝 [编号]",
            ),
            "order": 26,
        
            "text": "同意时消耗求方的生育丹并按求方胎次计;双方都必须在妇产科医院;孩子只进求方族谱,被求者不留记录"},
    },
)
async def ask_child(game_user_id: str, message: str, message_context: MessageContext) -> None:
    services = current_game_services()
    feature = services.features.hunpei
    command = input.parse_request(message)
    try:
        if command.action == "ask":
            asked = await feature.ask(game_user_id, command.argument, message_context.request_id)
            await send_player_markdown(reply.asked_values(asked), exit_key="求子-邀请")
            return
        if command.action in {"agree", "refuse"}:
            result = await feature.respond(game_user_id, command.argument, command.action == "agree")
            await send_player_markdown(reply.responded_values(result), exit_key="求子-回应")
            return
        pending = await feature.pending(game_user_id)
        await send_player_markdown(reply.pending_values(pending), exit_key="求子-待办")
    except HunpeiError as exc:
        await _send_failure("求子-失败", exc, message_context)
