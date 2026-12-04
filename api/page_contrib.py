"""页面声明契约：记录页面身份、正文与资源，不碰路由。

`PluginWeb` 装饰器调用 `declare_page` / `declare_view` 把页面记进 `_DECLARATIONS`；
`api/router.py` 启动时调 `install()` 把它们装成真实路由。
声明阶段不需要知道 router，装配阶段不需要知道插件，两者单向依赖。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from .deps import current_session
from .pages import PageSpec, registry
from .shell import page_headers, render_page


@dataclass(frozen=True)
class PageContribution:
    """菜单页面的完整声明：身份、正文、版式与同源资源。"""

    spec: PageSpec
    body: str
    layout: str = "page"
    stylesheets: tuple[str, ...] = ()
    module: str = ""
    image_sources: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageView:
    """动态详情页：有页面身份与路由，但不进菜单注册表。

    路由取 `spec.path`（带 `{参数}`），不另存一份。
    """

    spec: PageSpec
    body: str
    layout: str = "page"
    stylesheets: tuple[str, ...] = ()
    module: str = ""
    image_sources: tuple[str, ...] = ()


#: (插件 key, 页面)；顺序即装配顺序。
_DECLARATIONS: list[tuple[str, PageContribution | PageView]] = []


def declared_pages() -> tuple[PageContribution, ...]:
    """已登记的菜单页（不含动态详情页）；判据据此核对页面文档。"""

    return tuple(
        item for _plugin, item in _DECLARATIONS
        if isinstance(item, PageContribution)
    )


def _check_body(body: str, label: str) -> None:
    if not body.strip():
        raise ValueError(f"页面正文为空：{label}")


def declare_page(plugin: str, contribution: PageContribution) -> None:
    """登记一个菜单页；此时只记录，不改动任何 router。"""

    if not isinstance(contribution, PageContribution):
        raise TypeError("页面贡献必须是 PageContribution")
    _check_body(contribution.body, contribution.spec.key)
    registered = registry.get(contribution.spec.key)
    if registered is None:
        registry.register(contribution.spec)
    elif registered != contribution.spec:
        raise RuntimeError(f"PageSpec 不一致：{contribution.spec.key}")
    _DECLARATIONS.append((plugin, contribution))


def declare_view(plugin: str, view: PageView) -> None:
    """登记一个动态详情页；此时只记录，不改动任何 router。"""

    if not isinstance(view, PageView):
        raise TypeError("动态页面必须是 PageView")
    if not view.spec.path.startswith("/") or "{" not in view.spec.path:
        raise ValueError(f"动态页面路径必须带参数：{view.spec.path}")
    _check_body(view.body, view.spec.key)
    _DECLARATIONS.append((plugin, view))


def _handler(plugin: str, item: PageContribution | PageView) -> Callable:
    """把一条声明变成 FastAPI 处理函数。"""

    def render(request: Request) -> HTMLResponse:
        # 页面资源与正文同目录，统一挂在 `/g/<plugin>/web/` 下。
        prefix = f"/g/{plugin}/web"
        document = render_page(
            item.spec,
            body=item.body,
            session=current_session(request),
            layout=item.layout,
            stylesheets=tuple(f"{prefix}/{p.lstrip('/')}" for p in item.stylesheets),
            module=f"{prefix}/{item.module.lstrip('/')}" if item.module else "",
        )
        return HTMLResponse(document, headers=page_headers(item.image_sources))

    return render


def install(router: APIRouter) -> None:
    """把已登记的页面装进给定 router；由 `api/router.py` 启动时调用一次。"""

    # 按插件归组：每个插件一个子 router。
    grouped: dict[str, list[PageContribution | PageView]] = {}
    for plugin, item in _DECLARATIONS:
        grouped.setdefault(plugin, []).append(item)

    for plugin, items in grouped.items():
        plugin_router = APIRouter()
        for item in items:
            plugin_router.add_api_route(
                item.spec.path, _handler(plugin, item),
                methods=["GET"], include_in_schema=False,
            )
        router.include_router(plugin_router)


__all__ = [
    "PageContribution",
    "PageView",
    "declare_page",
    "declare_view",
    "declared_pages",
    "install",
]
