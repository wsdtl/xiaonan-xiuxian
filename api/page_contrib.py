"""应用级 Web 声明及装配。贡献方提供记录，由应用工厂一次性消费。"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.routing import compile_path

from launch.mount import NoCacheStaticFiles, PageAssetFiles

from .auth import PlatformSession
from .deps import PAGE_MEDIA_TYPE, current_session, require_csrf, require_owner, require_owner_page, wants_page_content
from .pages import PageRegistry, PageSpec
from .shell import JSON_HEADERS, page_headers, page_title, render_page


@dataclass(frozen=True)
class PageContribution:
    spec: PageSpec
    body: str | Callable[[PlatformSession], str]
    layout: str = "page"
    stylesheets: tuple[str, ...] = ()
    module: str = ""
    image_sources: tuple[str, ...] = ()
    style_scope: str = ""
    use_platform_assets: bool = False
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class PageView(PageContribution):
    """可直达的参数页，默认不进入门户。"""


EndpointAccess = Literal["public_read", "public_compute", "login", "owner_read", "owner_write"]
_METHODS = {
    "public_read": {"GET"}, "public_compute": {"POST"}, "login": {"POST"},
    "owner_read": {"GET"}, "owner_write": {"POST", "PUT", "PATCH", "DELETE"},
}
_ENDPOINT_DEPENDENCIES = {"owner_read": require_owner, "owner_write": require_csrf}


@dataclass(frozen=True)
class EndpointSpec:
    key: str
    method: str
    path: str
    access: EndpointAccess
    handler: Callable


@dataclass(frozen=True)
class WebContribution:
    component: str
    pages: tuple[PageContribution, ...] = ()
    endpoints: tuple[EndpointSpec, ...] = ()
    web_root: Path | None = None
    static_root: Path | None = None

    @property
    def web_prefix(self) -> str:
        return "/static/platform" if self.component == "platform" else f"/g/{self.component}/web"

    @property
    def static_prefix(self) -> str:
        return f"/g/{self.component}/static"


_PARAM = re.compile(r"\{([^{}:]+)(?::([^{}:]+))?\}")
_COMPONENT = re.compile(r"[a-z][a-z0-9_-]*")


def _route_shape(path: str) -> str:
    return _PARAM.sub(lambda match: "{" + (match[2] or "str") + "}", path)


def _route_order(path: str) -> tuple[int, ...]:
    # 逐段比较，文字路由在参数路由之前，兜底 path 参数放在最后。
    return tuple(2 if ":path}" in part else 1 if "{" in part else 0 for part in path.split("/"))


def _asset(contribution: WebContribution, path: str, label: str) -> str:
    parts = PurePosixPath(path)
    if (not path or parts.is_absolute() or ".." in parts.parts or "\\" in path
            or any(char in path for char in "?#%") or parts.suffix.lower() in {".html", ".htm"}):
        raise ValueError(f"{label} 资源路径无效：{path}")
    if contribution.web_root is None:
        raise ValueError(f"{label} 缺少页面资源根：{path}")
    root = contribution.web_root.resolve()
    source = (root / parts).resolve()
    if not source.is_relative_to(root) or not source.is_file():
        raise ValueError(f"{label} 资源不存在或超出资源根：{path}")
    return f"{contribution.web_prefix}/{parts.as_posix()}"


def _page_handler(item: PageContribution) -> Callable:
    spec = item.spec
    admin = spec.surface == "admin"

    def admin_session(request: Request, response: Response) -> PlatformSession:
        try:
            return (require_owner if wants_page_content(request) else require_owner_page)(request, response)
        except HTTPException as exc:
            exc.headers = {**(exc.headers or {}), "Vary": "Accept"}
            raise

    dependency = admin_session if admin else current_session

    def render(request: Request, session: PlatformSession | None = Depends(dependency)) -> Response:
        body = item.body(session) if callable(item.body) else item.body
        title = page_title(spec)
        active_menu = spec.active_menu or (spec.key if spec.show_in_menu else spec.parent)
        headers = page_headers(item.image_sources)
        if admin:
            headers["Vary"] = "Accept"
            if wants_page_content(request):
                return JSONResponse({
                    "key": spec.key, "title": title, "body": body, "module": item.module,
                    "stylesheets": item.stylesheets, "path_params": request.path_params,
                    "active_menu": active_menu, "layout": item.layout,
                }, media_type=PAGE_MEDIA_TYPE, headers={**JSON_HEADERS, "Vary": "Accept"})
        document = render_page(
            spec, body=body, session=session, layout=item.layout,
            stylesheets=item.stylesheets, module=item.module,
            pages=request.app.state.page_registry, page_key=item.style_scope,
            active_menu=active_menu, path_params=request.path_params,
        )
        return HTMLResponse(document, headers=headers)

    return render


def install(app: FastAPI, contributions: Iterable[WebContribution], *,
            builtins: Iterable[PageSpec] = ()) -> None:
    if hasattr(app.state, "page_registry"):
        return

    components = tuple(contributions)
    registry = PageRegistry()
    owners: dict[tuple[str, str], str] = {}
    mounted_prefixes: list[str] = []
    routes: list[tuple[str, str, dict]] = []
    mounts = []

    for route in app.routes:
        for method in getattr(route, "methods", ()) or ():
            owners[method, _route_shape(route.path)] = f"现有路由 {route.path}"
    for spec in builtins:
        registry.register(spec)

    def reserve(path: str, method: str, label: str) -> None:
        if (not path.startswith("/") or "//" in path or any(c in path for c in "?#\\")
                or any(c.isspace() for c in path) or re.search(r"[{}]", _PARAM.sub("", path))):
            raise ValueError(f"{label} 路径无效：{path}")
        try:
            compile_path(path)
        except (AssertionError, ValueError) as exc:
            raise ValueError(f"{label} 路径无效：{path}") from exc
        if any(path == prefix or path.startswith(prefix + "/") for prefix in ("/static", "/g")):
            raise ValueError(f"{label} 占用静态资源前缀：{path}")
        key = method, _route_shape(path)
        if key in owners:
            raise ValueError(f"{label} 与 {owners[key]} 路径冲突：{method} {path}")
        owners[key] = label

    seen: set[str] = set()
    for component in components:
        name = component.component
        if not _COMPONENT.fullmatch(name) or name in seen:
            raise ValueError(f"Web 组件标识无效或重复：{name}")
        seen.add(name)
        keys: set[str] = set()
        for prefix, root, factory, suffix in (
            (component.web_prefix, component.web_root, PageAssetFiles, "web"),
            (component.static_prefix, component.static_root, NoCacheStaticFiles, "static"),
        ):
            if root is None:
                continue
            if not root.is_dir() or prefix in mounted_prefixes:
                raise ValueError(f"{name} 资源根不存在或重复：{prefix} → {root}")
            mounted_prefixes.append(prefix)
            mounts.append((prefix, factory(directory=str(root)), f"{name}-{suffix}"))

        for entry in (*component.pages, *component.endpoints):
            key = entry.spec.key if isinstance(entry, PageContribution) else entry.key
            label = f"{name}:{key}"
            if not key or key in keys:
                raise ValueError(f"Web 声明键为空或重复：{label}")
            keys.add(key)
            if isinstance(entry, PageContribution):
                spec = entry.spec
                reserve(spec.path, "GET", label)
                valid_body = (callable(entry.body) and spec.access == "owner") or (isinstance(entry.body, str) and entry.body.strip())
                if spec.plugin != name or not valid_body or entry.layout not in {"page", "wide", "full", "bare"}:
                    raise ValueError(f"{label} 页面归属、正文或版式无效：{spec.path}")
                if isinstance(entry, PageView):
                    spec = spec.derive(show_on_home=False, show_in_nav=False)
                if spec.surface == "admin" and isinstance(entry, PageView):
                    spec = spec.derive(show_in_menu=False)
                if _PARAM.search(spec.path) and (spec.show_on_home or spec.show_in_nav or (spec.surface == "admin" and spec.show_in_menu)):
                    raise ValueError(f"{label} 参数页必须隐藏菜单入口：{spec.path}")
                registry.register(spec)
                assets = component
                if entry.use_platform_assets:
                    assets = next((item for item in components if item.component == "platform"), None)
                    if assets is None:
                        raise ValueError(f"{label} 缺少平台资源声明")
                page = replace(entry, spec=spec,
                               stylesheets=tuple(_asset(assets, p, label) for p in entry.stylesheets),
                               module=_asset(assets, entry.module, label) if entry.module else "")
                handler = _page_handler(page)
                for index, path in enumerate((spec.path, *entry.aliases)):
                    if index:
                        reserve(path, "GET", label)
                        if _PARAM.search(path):
                            raise ValueError(f"{label} 页面别名不能带参数：{path}")
                    routes.append((path, "GET", {"endpoint": handler, "include_in_schema": False,
                                                "response_class": HTMLResponse,
                                                "name": key if index == 0 else f"{key}-alias-{index}"}))
            else:
                if entry.method not in _METHODS.get(entry.access, ()) or not callable(entry.handler):
                    raise ValueError(f"{label} 端点方法或权限无效：{entry.method} {entry.access}")
                reserve(entry.path, entry.method, label)
                dependency = _ENDPOINT_DEPENDENCIES.get(entry.access)
                routes.append((entry.path, entry.method, {
                    "endpoint": entry.handler, "dependencies": [Depends(dependency)] if dependency else [],
                    "response_class": JSONResponse, "name": key,
                }))

    registry.validate_admin_tree()
    router = APIRouter()
    for path, method, options in sorted(routes, key=lambda item: _route_order(item[0])):
        router.add_api_route(path, methods=[method], **options)
    registry.seal()
    app.include_router(router)
    for prefix, files, name in mounts:
        app.mount(prefix, files, name=name)
    app.state.page_registry = registry
    app.state.web_contributions = components


__all__ = ["EndpointSpec", "PageContribution", "PageView", "WebContribution", "install"]
