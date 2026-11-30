"""系统推送发送入口：使用显式目标，可选消息头。"""

from __future__ import annotations

from launch.adapter import MENTION_NONE, ReplyTarget
from message import Header, RawImage, RawMedia, RawText, RenderedTemplate, send


async def send_system_message(
    message: RawImage | RawMedia | RawText | RenderedTemplate,
    target: ReplyTarget,
    *,
    header: Header | None = None,
    mention: str | None = None,
    is_log: bool = True,
    request_id: object | None = None,
    proactive: bool = False,
) -> bool:
    """发送系统推送；不读当前上下文，目标必须显式。"""

    if not isinstance(target, ReplyTarget):
        raise TypeError("系统推送必须提供显式 ReplyTarget")

    return await send(
        message,
        header=header,
        target=target,
        mention=mention if mention is not None else MENTION_NONE,
        is_log=is_log,
        request_id=request_id,
        proactive=proactive,
    )


__all__ = ["send_system_message"]
