"""只读页面共用的响应头、模板文案与失败回执。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

from api.deps import current_session
from api.shell import Layout, page_headers, render_public_plugin_page
from launch.paths import static_url
from message.md_templates import MarkdownTemplateError

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.wangye import WangyeScope

from .pages import page_spec


#: 已登记的网页文案：页面 → 键。页面模块在导入时登记，启动时由 validate_page_texts 逐键核对。
_PAGE_TEXTS: dict[str, set[str]] = {}


def page_text(page: str, keys: tuple[str, ...]) -> Callable[[str], str]:
    """登记并返回网页文案读取器：本组件的 `<页面>网页文案` 展示数据集，按中文键取句。

    键在这里登记一次；启动时缺键、空句直接报错，不等到有人打开页面才发现。
    """

    dataset = page + "网页文案"
    declared = _PAGE_TEXTS.setdefault(page, set())
    declared.update(keys)

    def render(key: str) -> str:
        if key not in declared:
            raise MarkdownTemplateError(f"{dataset} 未登记网页文案:{key}")
        return _page_sentence(current_game_services().core.data, page, key)

    return render


def _page_sentence(data, page: str, key: str) -> str:
    dataset = page + "网页文案"
    values = data.dataset(dataset).get(page)
    if not isinstance(values, Mapping) or key not in values:
        raise MarkdownTemplateError(f"{dataset} 缺少文案键:{key}")
    text = str(values[key]).strip()
    if not text:
        raise MarkdownTemplateError(f"{dataset} 网页文案为空:{key}")
    return text


def validate_page_texts(data) -> None:
    """启动校验：每个已登记的网页文案键都要在数据集里有非空句子。"""

    problems: list[str] = []
    for page, keys in sorted(_PAGE_TEXTS.items()):
        for key in sorted(keys):
            try:
                _page_sentence(data, page, key)
            except (MarkdownTemplateError, KeyError, LookupError) as exc:
                problems.append(str(exc))
    if problems:
        raise MarkdownTemplateError("网页文案不完整：\n" + "\n".join(problems))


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

#: JSON 数据接口的基础响应头：不发缓存、禁止内容嗅探。HTML 页面头由平台 page_headers 给出。
PAGE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def plugin_page(
    request: Request,
    key: str,
    template: str,
    *,
    layout: Layout = "bare",
    stylesheets: tuple[str, ...] = (),
    scripts: tuple[str, ...] = (),
    modules: tuple[str, ...] = (),
    module: str = "",
    image_sources: tuple[str, ...] = (),
) -> HTMLResponse:
    """读取同名正文片段，装进平台框架。module 是遵循 mount 契约的页面模块。"""

    page = page_spec(key)
    prefix = f"/g/{page.plugin}"
    body = Path(__file__).with_name(f"{template}.html").read_text(encoding="utf-8")
    document = render_public_plugin_page(
        page,
        body=body,
        session=current_session(request),
        layout=layout,
        stylesheets=tuple(prefix + static_url(path) for path in stylesheets),
        scripts=tuple(prefix + static_url(path) for path in scripts),
        modules=tuple(prefix + static_url(path) for path in modules),
        module=prefix + static_url(module) if module else "",
    )
    return HTMLResponse(document, headers=page_headers(image_sources))


def tool_page(
    request: Request,
    key: str,
    assets: str,
    *,
    stylesheet: bool = False,
    layout: Layout = "page",
    image_sources: tuple[str, ...] = (),
) -> HTMLResponse:
    """工具页：正文片段 + tool/<assets>/app.js 页面模块，可选本页样式。"""

    directory = f"tool/{assets}"
    return plugin_page(
        request, key, key,
        layout=layout,
        stylesheets=(f"{directory}/style.css",) if stylesheet else (),
        module=f"{directory}/app.js",
        image_sources=image_sources,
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
    "validate_page_texts",
]
