"""只读页面共用的响应头、模板文案与失败回执。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from fastapi.responses import HTMLResponse, JSONResponse

from message.md_templates import MarkdownTemplateError

from plugins.xiuxian.game.app import current_game_services

from ..features.wangye import WangyeScope
from ..md_branch import render_branch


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

#: 只读看板统一的基础响应头：不发缓存、按内容嗅探。
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}

def static_html(path: Path, *, image_sources: tuple[str, ...] = ()) -> HTMLResponse:
    """按统一的缓存、同源及防嵌入策略下发插件静态页。"""

    directives = ["default-src 'self'"]
    if image_sources:
        directives.append("img-src 'self' " + " ".join(image_sources))
    directives.extend((
        "style-src 'self'", "script-src 'self'", "connect-src 'self'",
        "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'",
    ))
    return HTMLResponse(path.read_text(encoding="utf-8"), headers={
        **PAGE_HEADERS,
        "Content-Security-Policy": "; ".join(directives),
        "Referrer-Policy": "no-referrer",
        "X-Frame-Options": "DENY",
    })


def failure(message: str, status: int = 400) -> JSONResponse:
    """只读看板共用的失败回执：一条错误正文，状态码默认 400。"""

    return JSONResponse({"error": message}, status_code=status, headers=PAGE_HEADERS)


__all__ = [
    "PAGE_HEADERS",
    "failure",
    "page_text",
    "select_public_scope",
    "static_html",
]
