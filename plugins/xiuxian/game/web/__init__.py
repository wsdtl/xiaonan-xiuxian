"""xiuxian 组件 Web 边界。"""

from .pages import register_pages
from .router import router

__all__ = ["register_pages", "router"]
