"""平台组件装载与启停；不依赖任何组件契约包。"""

from __future__ import annotations

import importlib
import json
import os
import re
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path

from launch.config import config

INVALID_PLUGIN = "__invalid__"
_ACTIVE: ContextVar[str] = ContextVar("active_plugin", default="")


def _raw(name: str) -> str:
    value = config.custom.get(name)
    if value is not None:
        return str(value).strip()
    return os.environ.get(name, "").strip()


def plugin_mode() -> bool:
    return "PLUGINS_ENABLED" in config.custom or "PLUGINS_ENABLED" in os.environ


def enabled_plugins() -> tuple[str, ...]:
    if not plugin_mode():
        return ("xiuxian", "status", "md")
    raw = _raw("PLUGINS_ENABLED")
    if not raw:
        return ()
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("PLUGINS_ENABLED 必须是 JSON 数组") from exc
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError("PLUGINS_ENABLED 必须是字符串数组")
    result: list[str] = []
    for item in value:
        key = str(item or "").strip().lower()
        if key and key not in result:
            result.append(key)
    return tuple(result)


def active_plugin() -> str:
    return str(_ACTIVE.get() or "").strip().lower()


def set_active_plugin(key: str):
    return _ACTIVE.set(str(key or "").strip().lower())


def reset_active_plugin(token) -> None:
    _ACTIVE.reset(token)


def plugin_for_message(*, group_id: str = "", private: bool = False) -> str:
    """按群隔离配置决定消息归属插件；未配置隔离时返回空（不隔离）。

    只有显式配置了 `GROUP_PLUGINS`（按群分插件）或 `DEFAULT_PLUGIN`（默认插件）
    才启用隔离；两样都没配时返回空串，所有插件命令平等可用。绝不按启用列表顺序
    猜测默认插件。
    """

    keys = enabled_plugins()
    if not keys:
        return ""
    raw = _raw("GROUP_PLUGINS")
    default = _raw("DEFAULT_PLUGIN")
    if not raw and not default:
        return ""
    if raw and not private and group_id:
        try:
            mapping = json.loads(raw)
        except json.JSONDecodeError:
            return INVALID_PLUGIN
        if not isinstance(mapping, dict):
            return INVALID_PLUGIN
        value = str(mapping.get(str(group_id), "") or "").strip().lower()
        if value:
            return value if value in keys else INVALID_PLUGIN
    if default:
        return default if default in keys else INVALID_PLUGIN
    return ""


class PluginRuntime:
    """只做三件事：按白名单 import、调用 setup、收集可选静态/路由。"""

    def __init__(self, *, root: Path | str | None = None) -> None:
        self.root = Path(root) if root is not None else config.base_dir / "plugins"
        self._loaded = False
        self._failed = False
        self._keys: tuple[str, ...] = ()
        self._modules: list[tuple[str, object]] = []

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self, *, remove_pages: Callable[[str], None] | None = None) -> tuple[object, ...]:
        if self._failed:
            raise RuntimeError("插件装配已失败，请修正配置后重启进程")
        keys = enabled_plugins()
        if self._loaded:
            if keys != self._keys:
                raise RuntimeError("插件启用列表已变更，请重启进程")
            return tuple(module for _, module in self._modules)
        for key in keys:
            folder = self.root / key
            if not re.fullmatch(r"[a-z_][a-z0-9_]*", key):
                raise ValueError(f"无效插件标识：{key!r}")
            if not (folder / "__init__.py").is_file():
                raise ValueError(f"启用的插件不存在：{key}")
        from launch.adapter.local import LocalEventHandler
        from launch.adapter.qq_protocol.processor import registry
        from launch.on_event import OnEvent
        from launch.schedulers import Scheduler

        registrations = (OnEvent.connect_list, OnEvent.disconnect_list, Scheduler.jobs)
        lengths = tuple(len(items) for items in registrations)
        attempted = []
        try:
            for key in keys:
                attempted.append(key)
                token = set_active_plugin(key)
                try:
                    module = importlib.import_module(f"plugins.{key}")
                    setup = getattr(module, "setup", None)
                    if callable(setup):
                        setup()
                finally:
                    reset_active_plugin(token)
                self._modules.append((key, module))
        except BaseException:
            self._failed = True
            self._modules.clear()
            for items, length in zip(registrations, lengths, strict=True):
                del items[length:]
            for key in reversed(attempted):
                LocalEventHandler.remove_component(key)
                registry.remove_component(key)
                if remove_pages is not None:
                    remove_pages(key)
            raise
        self._keys = keys
        self._loaded = True
        return tuple(module for _, module in self._modules)

    def plugin_routers(self) -> tuple[tuple[str, object], ...]:
        result: list[tuple[str, object]] = []
        for key, module in self._modules:
            for name in ("web_router", "admin_router"):
                method = getattr(module, name, None)
                if callable(method):
                    router = method()
                    if router is not None:
                        result.append((key, router))
        return tuple(result)

    def page_contributions(self) -> tuple[tuple[str, tuple[object, ...], bool], ...]:
        """收集插件页面贡献；框架负责注册后的路由挂载。"""
        result: list[tuple[str, tuple[object, ...], bool]] = []
        for key, module in self._modules:
            method = getattr(module, "web_pages", None)
            if not callable(method):
                continue
            pages = tuple(method() or ())
            if pages:
                result.append((key, pages, bool(getattr(module, "legacy_web_paths", False))))
        return tuple(result)

    def page_views(self) -> tuple[tuple[str, tuple[object, ...], bool], ...]:
        """收集不进菜单的动态详情页；框架负责挂载。"""
        result: list[tuple[str, tuple[object, ...], bool]] = []
        for key, module in self._modules:
            method = getattr(module, "web_views", None)
            if not callable(method):
                continue
            views = tuple(method() or ())
            if views:
                result.append((key, views, bool(getattr(module, "legacy_web_paths", False))))
        return tuple(result)

    def static_mounts(self) -> tuple[tuple[str, Path], ...]:
        result: list[tuple[str, Path]] = []
        for key, module in self._modules:
            value = getattr(module, "static_dir", None)
            path = Path(value) if value is not None else None
            if path is not None and path.is_dir():
                result.append((key, path))
        return tuple(result)

    def mount(self, app: object) -> None:
        """路由与静态资源在同一个组件生命周期里注册。"""

        aliases = {
            key for key, module in self._modules
            if getattr(module, "legacy_web_paths", False)
        }
        for key, router in self.plugin_routers():
            if key in aliases:
                app.include_router(router, include_in_schema=False)
            app.include_router(router, prefix=f"/g/{key}")
        for key, directory in self.static_mounts():
            from launch.mount import NoCacheStaticFiles

            app.mount(
                f"/g/{key}/static",
                NoCacheStaticFiles(directory=str(directory)),
                name=f"plugin-static-{key}",
            )


runtime = PluginRuntime()

__all__ = [
    "INVALID_PLUGIN",
    "PluginRuntime",
    "active_plugin",
    "plugin_for_message",
    "plugin_mode",
    "enabled_plugins",
    "reset_active_plugin",
    "runtime",
    "set_active_plugin",
]
