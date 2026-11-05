"""就地交易的只读货架。

页面只做一件事：把货架摆出来，拼出要发的「购买」命令原文。
**卖什么、买不买得起不在这里判**：核心说什么页面就显示什么。
能不能读某个人的数据，由全局的「网页资源」开关说话。
"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse

from game.app import current_game_services
from launch.paths import static_path

from ...site import PAGE_CSP, PAGE_HEADERS, failure, to_jsonable

router = APIRouter(prefix="/jiaoyi")


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def jiaoyi_page() -> HTMLResponse:
    return HTMLResponse(
        static_path("tool", "jiaoyi", "index.html").read_text(encoding="utf-8"),
        headers={
            **PAGE_HEADERS,
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": PAGE_CSP,
        },
    )


@router.get("/data")
async def jiaoyi_data(
    scope: str = "", category: str = "", page: int = 1
) -> JSONResponse:
    services = current_game_services()
    scopes = await services.features.wangye.scopes()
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
    picked = scope.strip() or ("user:" + scopes[0].game_user_id)
    game_user_id = picked.removeprefix("user:")
    if game_user_id not in {item.game_user_id for item in scopes}:
        return failure("这个人没有公开网页资源")
    feature = services.features.jiaoyi
    # 逐键字面读：判据要看得见谁在读这份文案（两层结构，取「页面」那一节）。
    ui = {
        "标题": feature.copy("页面", "标题"),
        "说明": feature.copy("页面", "说明"),
        "挑人": feature.copy("页面", "挑人"),
        "没人公开": feature.copy("页面", "没人公开"),
        "货架": feature.copy("页面", "货架"),
        "类别": feature.copy("页面", "类别"),
        "页码": feature.copy("页面", "页码"),
        "上一页": feature.copy("页面", "上一页"),
        "下一页": feature.copy("页面", "下一页"),
        "空": feature.copy("页面", "空"),
        "命令": feature.copy("页面", "命令"),
        # 总览那节的货币名（「灵石」）：概览行要用，页面不许自己造这个词。
        "货币": feature.copy("总览", "货币"),
    }
    body: dict[str, object] = {
        "scopes": [
            {"id": "user:" + item.game_user_id, "name": item.name} for item in scopes
        ],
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
        body["overview"] = to_jsonable(overview)
        body["categories"] = categories
        body["category"] = chosen
        if chosen:
            body["page"] = to_jsonable(
                await feature.page(game_user_id, chosen, max(1, int(page)))
            )
        else:
            body["notice"] = feature.copy("页面", "空")
    except Exception as exc:
        body["notice"] = str(exc)
    return JSONResponse(body, headers=PAGE_HEADERS)


__all__ = ["router"]
