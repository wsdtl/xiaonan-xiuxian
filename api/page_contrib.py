"""页面贡献契约：插件声明一次，框架自动挂载。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.responses import Response

from .pages import PageSpec, registry


@dataclass(frozen=True)
class PageContribution:
    """一个页面入口及其处理器；页面元数据仍由 PageSpec 描述。"""

    spec: PageSpec
    handler: Callable[[Request], Response]


def mount_plugin_pages(
    app: object,
    plugin: str,
    contributions: tuple[PageContribution, ...] | list[PageContribution],
    *,
    legacy: bool = False,
) -> None:
    """由框架生成页面路由；插件只提供贡献清单，不自己挂页面。"""

    items = tuple(contributions)
    for contribution in items:
        if not isinstance(contribution, PageContribution):
            raise TypeError("页面贡献必须是 PageContribution")
        registered = registry.get(contribution.spec.key)
        if registered is not contribution.spec:
            raise RuntimeError(f"页面未注册或 PageSpec 不一致：{contribution.spec.key}")
    router = APIRouter()
    for contribution in items:
        router.add_api_route(
            contribution.spec.path,
            contribution.handler,
            methods=["GET"],
            include_in_schema=False,
        )
    app.include_router(router)
    if legacy:
        app.include_router(router, prefix=f"/g/{plugin}")


__all__ = ["PageContribution", "mount_plugin_pages"]
