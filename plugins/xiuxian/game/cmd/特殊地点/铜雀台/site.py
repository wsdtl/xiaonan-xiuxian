"""铜雀台看板。

页面只做两件事：把核心的预览摆出来，拼出要发的命令原文。
**规则不在这里判**：核心说什么页面就显示什么。
能不能读某个人的数据，由全局的「网页资源」开关说话。
"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse
from launch import logger

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.tongquetai import TongquetaiError
from plugins.xiuxian.game.features.tongquetai.failures import SeizeFailure
from plugins.xiuxian.game.md_branch import render_branch
from plugins.xiuxian.game.paths import static_path
from plugins.xiuxian.game.web.pages import page_path

from ...site import (
    static_html,
    PAGE_HEADERS,
    failure,
    page_text,
    select_public_scope,
)

from .md_reply import preview_actions

router = APIRouter(prefix=page_path("tongquetai"))

_PAGE_LABELS = (
    "标题", "说明", "挑人", "地点", "道侣", "层级", "丹药",
    "模式", "护契", "离契", "给", "收", "弃", "命令",
)
_PREVIEW_FAILURES = ("地点限制", "无同行道侣", "状态限制")
_PAGE_TEXT_KEYS = (*_PAGE_LABELS, *_PREVIEW_FAILURES, "范围未公开", "查询失败")


def _outcome_view(outcome: object) -> dict[str, object]:
    """一套归流方式的三个数与名字（给／收／弃都是这份数据里的词）。"""

    return {
        "给": int(outcome.offered),
        "收": int(outcome.accepted),
        "弃": int(outcome.discarded),
    }


def _preview_view(value: object) -> dict[str, object]:
    """按看板读取的字段投影铜雀台预览。"""

    return {
        "地点": str(value.location_name),
        "道侣": str(value.companion_name),
        "层级": int(value.companion_level),
        "丹药": str(value.medicine_name),
        "丹药齐备": bool(value.has_medicine),
        "修为": int(value.cultivation),
        "护契": _outcome_view(value.protected),
        "离契": _outcome_view(value.severed),
    }


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def tongquetai_page() -> HTMLResponse:
    return static_html(static_path("tool", "tongquetai", "index.html"))


@router.get("/data")
async def tongquetai_data(scope: str = "") -> JSONResponse:
    text = page_text("铜雀台", _PAGE_TEXT_KEYS)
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
            {"名称": action.label, "命令": action.data}
            for action in preview_actions(feature, preview)
        ]
    except LocationMissingError:
        body["notice"] = "location_missing"
    except (TongquetaiError, SeizeFailure):
        logger.exception("铜雀台网页查询失败: 用户 {}", game_user_id)
        return failure(text("查询失败"))
    return JSONResponse(body, headers=PAGE_HEADERS)


__all__ = ["router"]
