"""所有业务与驱动器共同遵守的消息语义协议。"""

from .builder import DocumentBuilder, M
from .icons import (
    SECTION_ICONS,
    icon_for,
    register_icons,
    register_title_icon_resolver,
)
from .render import coerce_message, render_local_message
from .schema import (
    Action,
    ClosingBlock,
    CommandLink,
    CommandTitleBlock,
    ContentLine,
    Document,
    DocumentMessage,
    HeaderBlock,
    ImageBlock,
    ImageMessage,
    Message,
    Progress,
    RenderedMessage,
    Status,
)
from .theme import TONES

__all__ = (
    "SECTION_ICONS",
    "TONES",
    "Action",
    "ClosingBlock",
    "CommandLink",
    "CommandTitleBlock",
    "ContentLine",
    "Document",
    "DocumentBuilder",
    "DocumentMessage",
    "HeaderBlock",
    "ImageBlock",
    "ImageMessage",
    "M",
    "Message",
    "Progress",
    "register_title_icon_resolver",
    "RenderedMessage",
    "Status",
    "coerce_message",
    "icon_for",
    "register_icons",
    "render_local_message",
)
