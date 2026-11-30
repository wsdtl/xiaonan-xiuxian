"""根级 message 的唯一发送出口。

业务、守卫、系统推送、辅助路由提示都必须经过这里，不允许直接调 manager。
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from .contracts import Header, RenderedTemplate
from .gateway import require_gateway
from .raw import RawText
from .render import coerce_message


async def send(
    message: object,
    *,
    header: Header | None = None,
    target: Any = None,
    mention: str | None = None,
    is_log: bool = True,
    request_id: object | None = None,
    proactive: bool = False,
) -> bool:
    """发送 raw 或模板消息；目标为空时由网关取当前会话。

    传 header 时为 Markdown 和纯文本添加头部。
    """

    payload = coerce_message(message)
    if payload is None:
        raise TypeError("message.send 只接受 RawText/RawImage/RawMedia/RenderedTemplate")
    if header is not None:
        payload = with_header(payload, header)
    return await require_gateway().send_message(
        payload,
        target=target,
        mention=mention,
        is_log=is_log,
        request_id=request_id,
        proactive=proactive,
    )


def with_header(message: object, header: Header) -> object:
    """为有正文的消息添加头部。"""

    if not isinstance(header, Header):
        raise TypeError(f"message.send 的 header 必须是 Header 或 None：{header!r}")
    line = header.line
    if not line:
        return message
    if isinstance(message, RenderedTemplate):
        markdown = f"{line}\n{message.markdown}" if message.markdown else line
        return replace(message, markdown=markdown)
    if isinstance(message, RawText):
        return replace(message, content=f"{line}\n{message.content}")
    # RawImage/RawMedia 没有文本正文承载头部，不强行改写。
    return message


__all__ = ["send", "with_header"]
