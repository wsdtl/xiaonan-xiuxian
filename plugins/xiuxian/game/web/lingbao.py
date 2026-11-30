"""按网页资源公开设置提供先天灵宝谱和只读使用提示。"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.innate_treasure import InnateTreasure
from plugins.xiuxian.game.features.xiantian_lingbao import InnateTreasureFeatureError
from .pages import page_path

from .responses import (
    tool_page,
    PAGE_HEADERS,
    failure,
    page_text,
    select_public_scope,
)

router = APIRouter(prefix=page_path("lingbao"))

_PAGE_LABELS = (
    "标题", "说明", "挑人", "当前", "没有当前", "没有自备", "自备", "命令",
    "谱标题", "谱行权柄", "谱行加成", "权柄", "效果",
    "世界共有", "页码超出范围", "读取失败",
)
_PAGE_TEXT_KEYS = (*_PAGE_LABELS, "范围未公开")
_TEXT = page_text("灵宝谱", _PAGE_TEXT_KEYS)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def lingbao_page(request: Request) -> HTMLResponse:
    return tool_page(request, "lingbao", "lingbao")


def _treasure_view(item: InnateTreasure, *, can_equip: bool = False) -> dict[str, str]:
    """将灵宝定义和效果投影到网页响应。"""

    effect = getattr(item, "effect", None)
    return {
        "id": item.treasure_id,
        "equip_command": f"使用 {item.treasure_id}" if can_equip else "",
        "name": str(item.name),
        "authority": str(item.authority),
        "description": str(item.description),
        "effect": {"node": effect.node, "ability": effect.ability} if effect is not None else None,
        "bonus": str(effect.node) if effect is not None else "",
    }


@router.get("/data")
async def lingbao_data(scope: str = "", page: int = 1, view: str = "") -> JSONResponse:
    text = _TEXT
    services = current_game_services()
    feature = services.features.xiantian_lingbao
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    game_user_id, scopes = selection.user, selection.choices
    if not scopes:
        return JSONResponse(
            {
                "scopes": [],
                "ui": {},
                "active": None,
                "owned": [],
            },
            headers=PAGE_HEADERS,
        )
    if not game_user_id:
        return failure(text("范围未公开"))
    ui = {
        **{key: text(key) for key in _PAGE_LABELS},
    }
    mode = "all" if view.strip() == "all" else "owned"
    try:
        got = (
            await feature.catalog(max(1, int(page)))
            if mode == "all"
            else await feature.inspect(game_user_id, page=max(1, int(page)))
        )
    except Exception as exc:
        if isinstance(exc, InnateTreasureFeatureError) and exc.last_page is not None:
            notice = "page_out_of_range"
            page_count = exc.last_page
        else:
            logger.exception("先天灵宝网页查询失败: 用户 {}", game_user_id)
            notice = "query_failed"
            page_count = 0
        return JSONResponse(
            {
                "scopes": scopes,
                "scope": "user:" + game_user_id,
                "ui": ui,
                "active": None,
                "owned": [],
                "page": 0,
                "page_count": page_count,
                "total": 0,
                "notice": notice,
            },
            headers=PAGE_HEADERS,
        )
    return JSONResponse(
        {
            "scopes": scopes,
            "scope": "user:" + game_user_id,
            "ui": ui,
            "mode": mode,
            "active": _treasure_view(got.active) if got.active else None,
            "owned": [
                _treasure_view(item, can_equip=mode == "owned" and item != got.active)
                for item in got.owned
            ],
            "page": got.page,
            "page_count": got.page_count,
            "total": got.total_count,
            "notice": "",
        },
        headers=PAGE_HEADERS,
    )


__all__ = ["router"]
