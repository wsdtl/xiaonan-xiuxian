"""平台身份绑定命令：bq / br，只认 OWNER_INTERNAL_ID。"""

from __future__ import annotations

from typing import Any

from launch.adapter import MENTION_NONE, MessageHandler
from message import RawText, send

from . import binding

_BINDING_TEXT = {
    "仅主人": "仅主人可用。",
    "仅群聊": "绑定命令仅在群聊可用。",
    "群号格式错误": "群号格式有误。",
    "群身份未建立": "当前群身份尚未建立。",
    "缺少目标": "请指定目标用户。",
    "目标用户不存在": "目标用户不存在。",
    "QQ号格式错误": "QQ 号格式有误。",
    "目标已有绑定": "目标已绑定其他 QQ，未覆盖。",
    "提及不一致": "目标与 @ 用户不一致，未绑定。",
    "服务不可用": "身份服务不可用。",
    "目标账号不存在": "目标账号不存在。",
    "当前群不存在": "当前群不存在。",
    "绑定失败": "绑定失败，未覆盖原绑定。",
    "群号冲突": "群号已属于其他群，未覆盖。",
    "QQ号冲突": "QQ 号已属于其他账号，未覆盖。",
}


def render_binding_reply(result: binding.BindResult) -> str:
    if result.reason == "待补群号":
        return "bq "
    if result.reason == "待补QQ号":
        return f"br@{result.target} "
    if result.reason == "群号已绑定":
        return f"已绑定群号 {result.number}。"
    if result.reason == "QQ号已绑定":
        return f"已绑定 {result.target} 的 QQ 为 {result.number}。"
    return _BINDING_TEXT[result.reason]


async def _reply(command: binding.BindCommand, game_user_id: str, message_context: Any) -> None:
    result = await binding.execute(
        command, game_user_id=game_user_id, message_context=message_context,
    )
    await send(RawText(render_binding_reply(result)), mention=MENTION_NONE)


_BINDING_METADATA = {
    "scope": "后台",
    "guard_rule": "始终可用",
    "hidden": True,
}


@MessageHandler.command(
    cmd="bq", metadata=_BINDING_METADATA, priority=100, block=True
)
async def bind_group_command(
    game_user_id: str, message: str, message_context: Any
) -> None:
    """bq [群号]：点击按钮回待补文本；补齐群号后绑定当前群。"""

    command = binding.parse_group_command(message)
    await _reply(command, game_user_id, message_context)


@MessageHandler.command(
    cmd="br", metadata=_BINDING_METADATA, priority=100, block=True
)
async def bind_user_command(
    game_user_id: str, message: str, message_context: Any
) -> None:
    """br 目标 [QQ号]：回调数据走这里；点击只回待补文本。"""

    command = binding.parse_user_command(
        message_context.raw_message, message, message_context.mention_ids
    )
    await _reply(command, game_user_id, message_context)


@MessageHandler.regex(
    binding.BR_AT_PATTERN, metadata=_BINDING_METADATA, priority=100, block=True
)
async def bind_user_at_command(
    game_user_id: str, message_context: Any
) -> None:
    """br@目标 [QQ号]：主人补齐 QQ 号后走这里。"""

    command = binding.parse_user_command(
        message_context.raw_message, mention_ids=message_context.mention_ids
    )
    await _reply(command, game_user_id, message_context)


__all__ = [
    "bind_group_command",
    "bind_user_at_command",
    "bind_user_command",
]
