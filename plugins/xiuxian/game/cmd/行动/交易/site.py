"""就地交易的只读货架。

页面只做一件事：把货架摆出来，拼出要发的「购买」命令原文。
**卖什么、买不买得起不在这里判**：核心说什么页面就显示什么。
能不能读某个人的数据，由全局的「网页资源」开关说话。
"""

from launch import logger
from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.jiaoyi import TradeError
from plugins.xiuxian.game.paths import static_path
from plugins.xiuxian.game.web.pages import page_path

from ...actions import page_button_label
from ...site import (
    PAGE_HEADERS,
    failure,
    page_text,
    select_public_scope,
    static_html,
)

from .md_reply import purchase_command

router = APIRouter(prefix=page_path("jiaoyi"))

_PAGE_LABELS = ("标题", "说明", "挑人", "货架", "类别", "页码", "空", "命令", "上一页", "下一页")
_PAGE_TEXT_KEYS = (*_PAGE_LABELS, "范围未公开", "无商城", "查询失败")


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def jiaoyi_page() -> HTMLResponse:
    return static_html(static_path("tool", "jiaoyi", "index.html"))


@router.get("/data")
async def jiaoyi_data(
    scope: str = "", category: str = "", page: int = 1
) -> JSONResponse:
    text = page_text("当地商城", _PAGE_TEXT_KEYS)
    services = current_game_services()
    feature = services.features.jiaoyi
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    game_user_id, scopes = selection.user, selection.choices
    if not scopes:
        return JSONResponse(
            {
                "scopes": [],
                "ui": {},
                "overview": None,
                "page": None,
                "categories": [],
                "notice": "",
            },
            headers=PAGE_HEADERS,
        )
    if not game_user_id:
        return failure(text("范围未公开"))
    ui = {
        **{key: text(key) for key in _PAGE_LABELS},
        "上一页": page_button_label(previous=True),
        "下一页": page_button_label(previous=False),
    }
    body: dict[str, object] = {
        "scopes": scopes,
        "scope": "user:" + game_user_id,
        "ui": ui,
        "categories": [],
        "category": "",
        "overview": None,
        "page": None,
        "notice": "",
    }
    try:
        overview = await feature.overview(game_user_id)
        categories = [item.category for item in overview.categories]
        chosen = (
            category
            if category in categories
            else (categories[0] if categories else "")
        )
        ui["货币"] = overview.currency
        body["overview"] = {
            "location_name": overview.location_name,
            "spirit_stones": overview.spirit_stones,
        }
        body["categories"] = categories
        body["category"] = chosen
        if chosen:
            shelf = await feature.page(game_user_id, chosen, max(1, page))
            body["page"] = {
                "page": shelf.page,
                "total_pages": shelf.total_pages,
                "products": [
                    {
                        "content_id": product.content_id,
                        "name": product.name,
                        "grade_name": product.grade_name,
                        "unit_price": product.unit_price,
                        "purchase_command": purchase_command(product),
                    }
                    for product in shelf.products
                ],
            }
        else:
            body["notice"] = ui["空"]
    except LocationMissingError:
        body.update(overview=None, categories=[], category="", page=None)
        body["notice"] = "location_missing"
    except TradeError:
        logger.exception("交易网页查询失败: 用户 {}", game_user_id)
        return failure(text("查询失败"))
    return JSONResponse(body, headers=PAGE_HEADERS)


__all__ = ["router"]
