"""宗门灵田的只读选地形台。

页面只做一件事：把这座设施可选的地形摆出来，拼出要发的命令原文。
**能不能选不在这里判**：核心说什么页面就显示什么。
能不能读某个人的数据，由全局的「网页资源」开关说话。
"""

from collections.abc import Mapping

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse

from game.app import current_game_services
from game.features.zongmen_shengchan import SectProductionFeatureError
from launch.paths import static_path

from ...presentation import duration
from ...site import PAGE_CSP, PAGE_HEADERS, failure

router = APIRouter(prefix="/lingtian")


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def lingtian_page() -> HTMLResponse:
    return HTMLResponse(
        static_path("tool", "lingtian", "index.html").read_text(encoding="utf-8"),
        headers={
            **PAGE_HEADERS,
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": PAGE_CSP,
        },
    )


@router.get("/data")
async def lingtian_data(scope: str = "") -> JSONResponse:
    services = current_game_services()
    scopes = await services.features.wangye.scopes()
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
    picked = scope.strip() or ("user:" + scopes[0].game_user_id)
    game_user_id = picked.removeprefix("user:")
    if game_user_id not in {item.game_user_id for item in scopes}:
        return failure("这个人没有公开网页资源")
    feature = services.features.zongmen_shengchan
    # 逐键字面读：判据要看得见谁在读这份文案（这一组是两层结构，取「灵田」那一层）。
    groups = feature.copy()
    group = groups.get("灵田", {}) if isinstance(groups, Mapping) else {}
    pick = (
        (lambda key: str(group.get(key) or ""))
        if isinstance(group, Mapping)
        else (lambda key: "")
    )
    usual = tuple(
        str(value).strip()
        for value in (group.get("页面常用命令") or ())
        if str(value).strip()
    )
    # 「通用」那一节数据里早有：灵田开没开、地形数量提示、当前地形的写法。
    common = groups.get("通用", {}) if isinstance(groups, Mapping) else {}
    pick_common = (
        (lambda key: str(common.get(key) or ""))
        if isinstance(common, Mapping)
        else (lambda key: "")
    )
    ui = {
        "标题": pick("页面标题"),
        "说明": pick("页面说明"),
        "挑人": pick("页面挑人"),
        "没人公开": pick("页面没人公开"),
        "地形": pick("页面地形"),
        "当前地形": pick("页面当前地形"),
        "未选": pick("页面未选"),
        "命令": pick("页面命令"),
        "常用": pick("页面常用"),
        "未开始": pick_common("未开始"),
        "开启说明": pick_common("开启说明"),
        "地形数量": pick_common("地形数量"),
        "未选地形": pick_common("未选地形"),
        "已选地形": pick_common("已选地形"),
    }
    value: dict[str, object] = {
        "scopes": [
            {"id": "user:" + item.game_user_id, "name": item.name} for item in scopes
        ],
        "scope": "user:" + game_user_id,
        "ui": ui,
        "terrains": list(feature.terrain_options("灵田")),
        "terrain": "",
        "notice": "",
        "usual": list(usual),
    }
    # 地形数量的提示用数据模板填；字数由这一处算，页面不自己拼句子。
    value["terrain_hint"] = ui["地形数量"].format_map({"数量": len(value["terrains"]), "资源": "灵植"})
    try:
        view = await feature.view("灵田", game_user_id)
        value["terrain"] = view.terrain
        value["started"] = view.started
        # 开没开、当前地形都用数据里的词；时长与聊天侧同一个 duration()。
        value["started_text"] = (
            ui["开启说明"].format_map({"时长": duration(view.facility.period_seconds)})
            if value["started"]
            else ui["未开始"]
        )
        value["terrain_text"] = (
            ui["已选地形"].format_map({"地形": value["terrain"]})
            if value["terrain"]
            else ui["未选地形"]
        )
    except SectProductionFeatureError as exc:
        value["notice"] = str(exc)
    return JSONResponse(value, headers=PAGE_HEADERS)


__all__ = ["router"]
