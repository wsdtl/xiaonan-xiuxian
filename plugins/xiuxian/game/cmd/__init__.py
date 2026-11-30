"""命令与 HTTP 展示入口聚合。"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path
from pkgutil import walk_packages

from fastapi import APIRouter

from plugins.xiuxian.game.web import pages as _web_pages  # noqa: F401 - 注册组件页面
from plugins.xiuxian.game.web.router import router as _web_router

def _load_plugin_routers() -> APIRouter:
    router = APIRouter()
    package_path = [str(Path(__file__).parent)]
    components = sorted(
        walk_packages(package_path, prefix=f"{__name__ }."),
        key=lambda item: item.name,
    )
    for plugin in components:
        if not plugin.ispkg:
            continue
        module = import_module(plugin.name)
        component_router = getattr(module, "router", None)
        if component_router is None:
            continue
        if not isinstance(component_router, APIRouter):
            raise TypeError(f"命令组件 router 必须是 APIRouter:{module .__name__ }")
        router.include_router(component_router)
    return router


router = _load_plugin_routers()
router.include_router(_web_router)


__all__ = ["router"]
