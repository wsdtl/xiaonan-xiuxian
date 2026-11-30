"""裂天原补天的只读看板。

页面**只负责挑**：节点与候选丹都由核心算，页面把结论摆整齐、把要发的命令原文渲染出来。
能不能读某个人的数据，由全局的「网页资源」开关说话——没开的人在这里读不到（连名字都不列）。
"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse
from launch import logger

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.butian import ButianError
from plugins.xiuxian.game.paths import static_path
from plugins.xiuxian.game.web.pages import page_path

from plugins.xiuxian.game.web.responses import (
    static_html,
    PAGE_HEADERS,
    failure,
    page_text,
    select_public_scope,
)

router = APIRouter(prefix=page_path("butian"))

_LABELS = (
    "标题", "说明", "挑人", "当前境界", "可补正", "不可补正", "候选丹", "丹药",
    "没有丹", "命令", "道侣", "没有道侣",
)
_TEXT_KEYS = (
    *_LABELS, "范围未公开", "查询失败", "缺少节点", "已经补正", "非纯突破", "来源不符", "节点查询失败",
)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def butian_page() -> HTMLResponse:
    return static_html(static_path("tool", "butian", "index.html"))


@router.get("/data")
async def butian_data(scope: str = "") -> JSONResponse:
    text = page_text("补天", _TEXT_KEYS)
    services = current_game_services()
    feature = services.features.butian
    try:
        wangye = services.features.wangye
        selection = select_public_scope(scope, await wangye.scopes())
        picked, game_user_id, scopes = selection.scope, selection.user, selection.choices
        if not scopes:
            return JSONResponse(
                {
                    "scopes": [],
                    "scope": "",
                    "ui": {},
                    "targets": [],
                    "candidates": [],
                    "medicine_id": "",
                },
                headers=PAGE_HEADERS,
            )
        if not game_user_id:
            return failure(text("范围未公开"))
        value = await feature.page(game_user_id)
        value["ui"] = {key: text(key) for key in _LABELS}
        for target in value["targets"]:
            for candidate in target["legal"]:
                candidate["command"] = f"补天 {target['kind']} {target['realm_id']} {candidate['id']}"
            if target["reason"]:
                target["reason"] = text(target["reason"])
        value["scopes"] = scopes
        value["scope"] = picked
        return JSONResponse(value, headers=PAGE_HEADERS)
    except ButianError:
        logger.exception("补天网页查询失败")
        return failure(text("查询失败"))


__all__ = ["router"]
