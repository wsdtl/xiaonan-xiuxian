"""页面贡献契约：插件声明一次，框架自动挂载页面与资源。"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .pages import PageSpec, register_page, registry


@dataclass(frozen=True)
class PageContribution:
    """一个页面的完整声明：身份、正文、版式与同源资源。"""

    spec: PageSpec
    body: str
    layout: str = "page"
    stylesheets: tuple[str, ...] = ()
    module: str = ""
    image_sources: tuple[str, ...] = ()


def _page_handler(contribution: PageContribution, plugin: str):
    def render(request: Request) -> HTMLResponse:
        from .deps import current_session
        from .shell import page_headers, render_public_plugin_page
        from launch.paths import static_url

        prefix = f"/g/{plugin}"
        document = render_public_plugin_page(
            contribution.spec,
            body=contribution.body,
            session=current_session(request),
            layout=contribution.layout,
            stylesheets=tuple(prefix + static_url(path) for path in contribution.stylesheets),
            module=prefix + static_url(contribution.module) if contribution.module else "",
        )
        return HTMLResponse(document, headers=page_headers(contribution.image_sources))

    return render


def mount_plugin_pages(
    app: object,
    plugin: str,
    contributions: tuple[PageContribution, ...] | list[PageContribution],
    *,
    legacy: bool = False,
) -> None:
    """由框架生成页面路由与资源引用；插件只声明清单。"""

    items = tuple(contributions)
    for contribution in items:
        if not isinstance(contribution, PageContribution):
            raise TypeError("页面贡献必须是 PageContribution")
        registered = registry.get(contribution.spec.key)
        if registered is None:
            register_page(contribution.spec)
        elif registered != contribution.spec:
            raise RuntimeError(f"PageSpec 不一致：{contribution.spec.key}")
        if not contribution.body.strip():
            raise ValueError(f"页面正文为空：{contribution.spec.key}")
    router = APIRouter()
    for contribution in items:
        router.add_api_route(
            contribution.spec.path,
            _page_handler(contribution, plugin),
            methods=["GET"],
            include_in_schema=False,
        )
    app.include_router(router)
    if legacy:
        app.include_router(router, prefix=f"/g/{plugin}")


__all__ = ["PageContribution", "mount_plugin_pages"]
