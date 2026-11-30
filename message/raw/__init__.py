"""默认消息：没有合适模板时使用的基础类型。"""

from .image import RawImage
from .media import RawMedia
from .text import RawText

__all__ = ("RawImage", "RawMedia", "RawText")
