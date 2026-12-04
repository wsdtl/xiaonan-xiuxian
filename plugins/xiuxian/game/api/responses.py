"""只读页面共用的响应头、模板文案与失败回执。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from fastapi.responses import JSONResponse
from message.md_templates import MarkdownTemplateError
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.data import JsonDataService
from plugins.xiuxian.game.features.wangye import WangyeScope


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


def _page_sentence(data: JsonDataService, page: str, key: str) -> str:
    dataset = page + "网页文案"
    values = data.dataset(dataset).get(page)
    if not isinstance(values, Mapping) or key not in values:
        raise MarkdownTemplateError(f"{dataset} 缺少文案键:{key}")
    text = str(values[key]).strip()
    if not text:
        raise MarkdownTemplateError(f"{dataset} 网页文案为空:{key}")
    return text


def validate_page_texts(data: JsonDataService) -> None:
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


def failure(message: str, status: int = 400) -> JSONResponse:
    """只读看板共用的失败回执：一条错误正文，状态码默认 400。"""

    return JSONResponse({"error": message}, status_code=status, headers=PAGE_HEADERS)


def ok(value: object, status: int = 200) -> JSONResponse:
    """只读看板共用的成功回执：正文原样返回，统一带不缓存头。"""

    return JSONResponse(value, status_code=status, headers=PAGE_HEADERS)


@dataclass(frozen=True)
class ScopeChoice:
    """范围解析结果：解析成功时带角色与下拉选项，否则带要回的空状态。"""

    scope: str
    game_user_id: str
    scopes: list[dict[str, str]]
    empty: JSONResponse | None


async def public_scope_or_empty(
    scope: str, empty_body: Mapping[str, object], text: Callable[[str], str],
) -> ScopeChoice:
    """只读看板的统一开场：先定范围，没发布角色就回空状态，选了不存在的角色就回失败。

    六个只读路由的开场一模一样，只有「空状态长什么样」不同，所以这里收口，
    调用方只传自己的 `empty_body`，拿到 `game_user_id` 继续自己的业务。

    用法：

        picked = await public_scope_or_empty(scope, {"items": []}, text)
        if picked.empty is not None:
            return picked.empty
        ... 用 picked.game_user_id 继续
    """

    services = current_game_services()
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    if not selection.choices:
        return ScopeChoice("", "", [], ok({"scopes": [], "ui": {}, **empty_body}))
    if not selection.user:
        return ScopeChoice(selection.scope, "", [], failure(text("范围未公开")))
    return ScopeChoice(selection.scope, selection.user, selection.choices, None)


__all__ = [
    "PAGE_HEADERS",
    "failure",
    "ok",
    "page_text",
    "ScopeChoice",
    "public_scope_or_empty",
    "select_public_scope",
    "validate_page_texts",
]
