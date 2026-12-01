"""系统级平台入口：页面注册、主人 session、公开/owner 页面壳。

launch 的 ROUTER_FOLDERS 挂载本包的 router。本包从 launch 取
config / identity / paths，并使用 message 的平台协议类型与发送出口；不依赖游戏层或辅助路由。
"""

from __future__ import annotations


from .auth import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    OwnerConfigError,
    PlatformSession,
    auth_service,
    console_password,
    owner_accounts,
    owner_internal_ids,
    parse_owner_entries,
    resolve_account_internal_id,
    session_payload,
)
from .deps import current_session, require_csrf, require_owner
from .page_contrib import PageContribution, PageView, mount_plugin_pages, mount_plugin_views
from .pages import (
    BUILTIN_PAGES,
    Access,
    PageRegistry,
    PageSpec,
    grouped_pages,
    owner_pages,
    page_specs,
    public_pages,
    register_page,
    registry,
)
from .router import router

__all__ = [
    "BUILTIN_PAGES",
    "Access",
    "CSRF_HEADER_NAME",
    "OwnerConfigError",
    "PageContribution",
    "PageRegistry",
    "PageView",
    "PageSpec",
    "PlatformSession",
    "SESSION_COOKIE_NAME",
    "SESSION_TTL_SECONDS",
    "auth_service",
    "console_password",
    "current_session",
    "grouped_pages",
    "mount_plugin_pages",
    "mount_plugin_views",
    "owner_accounts",
    "owner_internal_ids",
    "owner_pages",
    "page_specs",
    "parse_owner_entries",
    "public_pages",
    "register_page",
    "registry",
    "resolve_account_internal_id",
    "require_csrf",
    "require_owner",
    "router",
    "session_payload",
]
