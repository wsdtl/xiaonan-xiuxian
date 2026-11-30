"""铜雀台看板。

页面只做两件事：把核心的预览摆出来，拼出要发的命令原文。
**规则不在这里判**：核心说什么页面就显示什么。
能不能读某个人的数据，由全局的「网页资源」开关说话。
"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from launch import logger

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.tongquetai import TongquetaiError
from plugins.xiuxian.game.features.tongquetai import SeizeFailure
from .pages import page_path

from .responses import (
    tool_page,
    PAGE_HEADERS,
    failure,
    page_text,
    select_public_scope,
)


router = APIRouter(prefix=page_path("tongquetai"))

_PAGE_LABELS = (
    "标题", "说明", "挑人", "地点", "道侣", "层级", "丹药",
    "模式", "护契", "离契", "给", "收", "弃", "命令",
    "丹药齐备", "丹药缺失",
)
_PREVIEW_FAILURES = ("地点限制", "无同行道侣", "状态限制")
_PAGE_TEXT_KEYS = (*_PAGE_LABELS, *_PREVIEW_FAILURES, "范围未公开", "查询失败")
_TEXT = page_text("铜雀台", _PAGE_TEXT_KEYS)


def _outcome_view(outcome: object) -> dict[str, object]:
    """一套归流方式的三个数与名字（给／收／弃都是这份数据里的词）。"""

    return {
        "offered": int(outcome.offered),
        "accepted": int(outcome.accepted),
        "discarded": int(outcome.discarded),
    }


def _preview_view(value: object) -> dict[str, object]:
    """按看板读取的字段投影铜雀台预览。"""

    return {
        "location": str(value.location_name),
        "companion": str(value.companion_name),
        "companion_level": int(value.companion_level),
        "medicine": str(value.medicine_name),
        "has_medicine": bool(value.has_medicine),
        "cultivation": int(value.cultivation),
        "protected": _outcome_view(value.protected),
        "severed": _outcome_view(value.severed),
    }


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def tongquetai_page(request: Request) -> HTMLResponse:
    return tool_page(request, "tongquetai", "tongquetai")


@router.get("/data")
async def tongquetai_data(scope: str = "") -> JSONResponse:
    text = _TEXT
    services = current_game_services()
    feature = services.features.tongquetai
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    game_user_id, scopes = selection.user, selection.choices
    if not scopes:
        return JSONResponse(
            {
                "scopes": [], "ui": {},
                "preview": None, "notice": "", "modes": [],
            },
            headers=PAGE_HEADERS,
        )
    if not game_user_id:
        return failure(text("范围未公开"))
    ui = {
        **{key: text(key) for key in _PAGE_LABELS},
    }
    body: dict[str, object] = {
        "scopes": scopes,
        "scope": "user:" + game_user_id,
        "ui": ui,
        "preview": None,
        "notice": "",
        "modes": [],
    }
    try:
        preview = await feature.preview(game_user_id)
        body["preview"] = _preview_view(preview)
        body["modes"] = [
            {"name": str(action["标签"]), "command": str(action["命令"])}
            for action in feature.actions(has_medicine=preview.has_medicine)
        ]
    except LocationMissingError:
        body["notice"] = "location_missing"
    except (TongquetaiError, SeizeFailure):
        logger.exception("铜雀台网页查询失败: 用户 {}", game_user_id)
        return failure(text("查询失败"))
    return JSONResponse(body, headers=PAGE_HEADERS)


__all__ = ["router"]
