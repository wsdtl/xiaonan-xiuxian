"""系统级平台入口：页面注册、主人 session、公开/后台页面壳。

launch 的 ROUTER_FOLDERS 挂载本包的 router。本包从 launch 取
config / identity / paths，并使用 message 的平台协议类型与发送出口；不依赖游戏层或辅助路由。
"""

from __future__ import annotations

from .auth import PlatformSession
from .decorators import PluginWeb
from .deps import require_csrf, require_owner
from .page_contrib import EndpointSpec, PageContribution, PageView, WebContribution
from .pages import PageSpec
from .router import router, web_contribution

__all__ = [
    "EndpointSpec",
    "PageContribution",
    "PageSpec",
    "WebContribution",
    "PageView",
    "PlatformSession",
    "PluginWeb",
    "web_contribution",
    "require_csrf",
    "require_owner",
    "router",
]
