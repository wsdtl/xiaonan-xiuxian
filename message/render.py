"""协议中立消息渲染入口：只处理 文本、媒体和 Markdown。"""

from __future__ import annotations

from .contracts import RenderedMessage, RenderedTemplate
from .raw import RawImage, RawMedia, RawText


def coerce_message(value: object) -> object | None:
    """识别可发送的消息对象。"""

    if isinstance(value, (RenderedTemplate, RawText, RawImage, RawMedia)):
        return value
    return None


def render_local_message(value: object) -> object:
    """为本地驱动生成可断言的协议中立结果。"""

    if isinstance(value, RenderedTemplate):
        return RenderedMessage(
            kind="markdown",
            content=value.markdown,
            actions=value.actions,
        )
    if isinstance(value, RenderedMessage):
        return value
    if isinstance(value, RawText):
        return RenderedMessage(kind="text", content=value.content)
    if isinstance(value, RawImage):
        return RenderedMessage(kind="image", content=value.caption, image=value.image)
    if isinstance(value, RawMedia):
        return RenderedMessage(
            kind="media",
            content=value.caption,
            image=value.source,
        )
    return value
