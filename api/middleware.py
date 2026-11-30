"""为注册的公开插件 HTML 装配平台壳与会话导航。"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import HTMLResponse

from launch.config import config

from .deps import current_session
from .pages import PageSpec, registry
from .shell import render_plugin_page


_REPLACED_HEADERS = {
    b"cache-control", b"content-digest", b"content-length", b"content-md5",
    b"content-type", b"digest", b"etag", b"last-modified", b"repr-digest",
}


class LegacyPageShellMiddleware(BaseHTTPMiddleware):
    """只包公开页面 GET；后台页面由 require_owner 自己处理。"""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        if request.method != "GET":
            return response
        if response.status_code != 200:
            return response
        media_type = response.headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type != "text/html" or response.headers.get("content-encoding"):
            return response

        page = _page_for(request.url.path)
        if page is None or page.access != "public" or page.plugin == "platform" or page.explicit_shell:
            return response

        chunks = [chunk async for chunk in response.body_iterator]
        document = b"".join(chunks).decode("utf-8", errors="replace")
        rendered = render_plugin_page(
            title=f"{config.project.name} · {page.title}",
            document=document,
            page_key=page.key,
            session=current_session(request),
        )
        # 平台壳包含会话信息。旧缓存策略与正文校验值仅适用于插件响应。
        wrapped = HTMLResponse(rendered, headers={"Cache-Control": "no-store"})
        wrapped.raw_headers.extend(
            (name, value)
            for name, value in response.raw_headers
            if name.lower() not in _REPLACED_HEADERS
        )
        return wrapped


def _page_for(path: str) -> PageSpec | None:
    matches = (
        page for page in registry.all()
        if path == page.path or (
            page.path != "/" and path.startswith(page.path.rstrip("/") + "/")
        )
    )
    return max(matches, key=lambda page: len(page.path), default=None)


__all__ = ["LegacyPageShellMiddleware"]
