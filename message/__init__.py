"""消息协议：文本、媒体、Markdown 与通用发送出口。"""

from .contracts import (
    ActionCall,
    Header,
    RenderedMessage,
    RenderedTemplate,
    SendAction,
)
from .gateway import MessageGateway, bind_gateway, require_gateway
from .md_templates import MarkdownTemplate, MarkdownTemplateError, PluginTemplates, markdown_literal
from .raw import RawImage, RawMedia, RawText
from .render import coerce_message, render_local_message
from .send import send

__all__ = (
    "ActionCall",
    "Header",
    "MarkdownTemplate",
    "MarkdownTemplateError",
    "MessageGateway",
    "PluginTemplates",
    "RawImage",
    "RawMedia",
    "RawText",
    "RenderedMessage",
    "RenderedTemplate",
    "SendAction",
    "bind_gateway",
    "coerce_message",
    "markdown_literal",
    "render_local_message",
    "require_gateway",
    "send",
)
