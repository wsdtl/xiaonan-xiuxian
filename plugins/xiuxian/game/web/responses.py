"""只读页面共用的响应头、模板文案与失败回执。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from api.deps import current_session
from api.shell import render_public_plugin_page
from launch.paths import static_url
from message.md_templates import MarkdownTemplateError

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.wangye import WangyeScope

from .pages import page_spec


def page_text(page: str, keys: tuple[str, ...]) -> Callable[[str], str]:
    """网页文案读取器：本组件的 `<页面>网页文案` 展示数据集，按中文键取句。"""

    dataset = page + "网页文案"

    def render(key: str) -> str:
        if key not in keys:
            raise MarkdownTemplateError(f"{dataset} 未登记网页文案:{key}")
        documents = current_game_services().core.data.dataset(dataset)
        values = documents.get(page)
        if not isinstance(values, Mapping) or key not in values:
            raise MarkdownTemplateError(f"{dataset} 缺少文案键:{key}")
        text = str(values[key]).strip()
        if not text:
            raise MarkdownTemplateError(f"{dataset} 网页文案为空:{key}")
        return text

    return render


@dataclass(frozen=True)
class PublicScope:
    scope: str
    user: str
    choices: list[dict[str, str]]


def select_public_scope(
    scope: str, published: Sequence[WangyeScope],
) -> PublicScope:
    """返回请求范围、匹配的公开角色和下拉选项。未匹配时角色为空。"""
    if not published:
        return PublicScope("", "", [])
    selected = scope.strip() or f"user:{published[0].game_user_id}"
    user = selected.removeprefix("user:")
    if not any(item.game_user_id == user for item in published):
        user = ""
    choices = [{"id": f"user:{item.game_user_id}", "name": item.name} for item in published]
    return PublicScope(selected, user, choices)

#: 只读看板统一的基础响应头：不发缓存、禁止内容嗅探。
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _html_headers(image_sources: tuple[str, ...] = ()) -> dict[str, str]:
    directives = ["default-src 'self'"]
    if image_sources:
        directives.append("img-src 'self' " + " ".join(image_sources))
    directives.extend((
        "style-src 'self'", "script-src 'self'", "connect-src 'self'",
        "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'",
    ))
    return {
        **PAGE_HEADERS,
        "Content-Security-Policy": "; ".join(directives),
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
    }


def plugin_page(
    request: Request,
    key: str,
    template: str,
    *,
    stylesheets: tuple[str, ...] = (),
    scripts: tuple[str, ...] = (),
    modules: tuple[str, ...] = (),
    image_sources: tuple[str, ...] = (),
) -> HTMLResponse:
    page = page_spec(key)
    prefix = f"/g/{page.plugin}"
    body = Path(__file__).with_name(f"{template}.html").read_text(encoding="utf-8")
    document = render_public_plugin_page(
        page,
        body=body,
        session=current_session(request),
        stylesheets=tuple(prefix + static_url(path) for path in stylesheets),
        scripts=tuple(prefix + static_url(path) for path in scripts),
        modules=tuple(prefix + static_url(path) for path in modules),
    )
    return HTMLResponse(document, headers=_html_headers(image_sources))


def tool_page(request: Request, key: str, assets: str, *, common_script: bool = False) -> HTMLResponse:
    directory = f"tool/{assets}"
    app = f"{directory}/app.js"
    return plugin_page(
        request, key, key,
        stylesheets=(f"{directory}/style.css",),
        scripts=("common.js", app) if common_script else (),
        modules=() if common_script else (app,),
    )


def failure(message: str, status: int = 400) -> JSONResponse:
    """只读看板共用的失败回执：一条错误正文，状态码默认 400。"""

    return JSONResponse({"error": message}, status_code=status, headers=PAGE_HEADERS)


__all__ = [
    "PAGE_HEADERS",
    "failure",
    "page_text",
    "select_public_scope",
    "plugin_page",
    "tool_page",
]
