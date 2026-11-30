"""宗门灵田的只读选地形台。

页面只做一件事：把这座设施可选的地形摆出来，拼出要发的命令原文。
**能不能选不在这里判**：核心说什么页面就显示什么。
能不能读某个人的数据，由全局的「网页资源」开关说话。
"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from launch import logger

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.zongmen_shengchan import SectProductionFeatureError
from plugins.xiuxian.game.features.zongmen_shengchan import ProductionFailure
from .pages import page_path

from .responses import (
    tool_page,
    PAGE_HEADERS,
    failure,
    page_text,
    select_public_scope,
)
from plugins.xiuxian.game.features.zongmen_shengchan.terrain_text import terrain_command, terrain_name
from plugins.xiuxian.game.presentation import format_duration

router = APIRouter(prefix=page_path("lingtian"))

_LABELS = ("标题", "说明", "挑人", "地形", "当前地形", "未选", "命令", "常用", "已开启", "未开启", "地形说明", "随机地形")
_NOTICES = ("未入宗门", "园区限制", "宗主权限", "状态限制")
_TEXT_KEYS = (*_LABELS, *_NOTICES, "范围未公开", "查询失败")
_TEXT = page_text("灵田", _TEXT_KEYS)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def lingtian_page(request: Request) -> HTMLResponse:
    return tool_page(request, "lingtian", "lingtian")


@router.get("/data")
async def lingtian_data(scope: str = "") -> JSONResponse:
    text = _TEXT
    services = current_game_services()
    feature = services.features.zongmen_shengchan
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    game_user_id, scopes = selection.user, selection.choices
    if not scopes:
        return JSONResponse(
            {
                "scopes": [],
                "ui": {},
                "terrains": [],
                "terrain": "",
                "notice": "",
                "usual": [],
            },
            headers=PAGE_HEADERS,
        )
    if not game_user_id:
        return failure(text("范围未公开"))
    ui = {
        key: text(key) for key in _LABELS
    }
    terrains = list(feature.terrain_options("灵田"))
    value: dict[str, object] = {
        "scopes": scopes,
        "scope": "user:" + game_user_id,
        "ui": ui,
        "terrains": terrains,
        "terrain": "",
        "notice": "",
        "usual": [],
        "terrain_commands": {},
    }
    try:
        view = await feature.view("灵田", game_user_id)
        usual = ["灵田"]
        if view.can_collect:
            if view.started:
                usual.append("灵田 收取")
                if view.facility.terrain_options:
                    usual.append("灵田 选地形")
            else:
                usual.append("灵田 开启")
        value["usual"] = usual
        if view.started and view.can_collect and view.terrain:
            value["usual"].append("灵田 清地形")
        value["terrain_commands"] = {
            pool: command for pool in terrains if (command := terrain_command(view, pool))
        }
        value["terrain"] = view.terrain
        value["started"] = view.started
        value["period"] = format_duration(view.facility.period_seconds)
        value["terrain_kind"] = "灵植" if view.facility.kind == "灵田" else "灵矿"
        value["terrain_label"] = terrain_name(view.terrain)
    except LocationMissingError:
        value["notice"] = "location_missing"
    except (ProductionFailure, SectProductionFeatureError):
        logger.exception("灵田网页查询失败: 用户 {}", game_user_id)
        return failure(text("查询失败"))
    return JSONResponse(value, headers=PAGE_HEADERS)


__all__ = ["router"]
