"""万珍殿的只读捐入台。

页面只做一件事：把「你有的成品」摆出来，提供可复制的捐入命令。
**门槛与规则不重推**：万珍殿读口与捐入都是核心的事，核心说什么页面就显示什么。
能不能读某个人的数据，由全局的「网页资源」开关说话。
"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse
from launch import logger

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.innate_treasure import InnateTreasureEffect
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.presentation import ItemRef, format_item_ref
from plugins.xiuxian.game.features.zongmen_wanzhen import SectAssetFailure, WanzhenFailure, WanzhenFeatureError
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

router = APIRouter(prefix=page_path("wanzhen"))

_PAGE_LABELS = ("标题", "说明", "挑人", "分类", "成品", "数量", "命令", "没有成品", "灵宝", "无灵宝")
_PAGE_NOTICES = ("未入宗门", "园区限制")
_PAGE_TEXT_KEYS = (*_PAGE_LABELS, *_PAGE_NOTICES, "范围未公开", "查询失败")


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def wanzhen_page() -> HTMLResponse:
    return static_html(static_path("tool", "wanzhen", "index.html"))


def _effect_view(effect: InnateTreasureEffect | None) -> dict[str, object] | None:
    """灵宝效果的结构化投影：能力与数值由前端排版。"""

    if effect is None:
        return None
    for field in ("比例", "数量", "次数", "进度"):
        raw = effect.values.get(field)
        if raw is not None:
            is_ratio = field == "比例"
            return {"能力": effect.ability, "数值": round(float(raw) * 100) if is_ratio else raw, "百分数": is_ratio}
    return {"能力": effect.ability}


async def _entries(services, game_user_id: str) -> list[dict[str, object]]:
    """投影捐入台的成品与加成说明。"""

    rows = await services.features.zongmen_wanzhen.own_products(game_user_id)
    return [
        {
            "subcategory": row.subcategory,
            "id": row.content_id,
            "key": row.entry_key,
            "grade": row.grade_id,
            "quantity": row.quantity,
            "name": row.name,
            "treasure": row.treasure_id,
            "treasure_name": row.treasure_name,
            "treasure_effect": _effect_view(row.treasure_effect),
        }
        for row in rows
    ]


@router.get("/data")
async def wanzhen_data(scope: str = "") -> JSONResponse:
    text = page_text("万珍殿", _PAGE_TEXT_KEYS)
    services = current_game_services()
    feature = services.features.zongmen_wanzhen
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    game_user_id, scopes = selection.user, selection.choices
    if not scopes:
        return JSONResponse(
            {
                "scopes": [],
                "ui": {},
                "categories": [],
                "items": [],
                "vault": "",
                "notice": "",
            },
            headers=PAGE_HEADERS,
        )
    if not game_user_id:
        return failure(text("范围未公开"))
    ui = {
        **{key: text(key) for key in _PAGE_LABELS},
    }
    categories = feature.categories()
    items: list[dict[str, object]] = []
    notice = ""
    page_number = 0
    page_count = 0
    try:
        listed = await feature.page(game_user_id, "全部", 1)
        everything = await _entries(services, game_user_id)
        page_number = listed.page
        page_count = listed.page_count
    except LocationMissingError:
        everything = []
        notice = "location_missing"
    except (SectAssetFailure, WanzhenFailure, WanzhenFeatureError):
        logger.exception("万珍殿网页查询失败: 用户 {}", game_user_id)
        return failure(text("查询失败"))
    for name, subs in categories:
        for row in everything:
            if str(row["subcategory"]) in subs:
                reference = row["id"]
                if name == "阵法":
                    reference = row["key"]
                elif name == "丹药":
                    reference = format_item_ref(ItemRef(item=row["id"], grade=row["grade"]))
                items.append({
                    "category": name,
                    **row,
                    "donation_command": f"万珍殿 捐入 {name} {reference}",
                    "quantity_required": name != "阵法",
                })
    value: dict[str, object] = {
        "scopes": scopes,
        "scope": "user:" + game_user_id,
        "ui": ui,
        # 每类带上自己的条数：空类在页面上标成 0，不再看着像一个正常分类。
        "categories": [
            {
                "name": name,
                "count": sum(1 for item in items if item["category"] == name),
            }
            for name, _subs in categories
        ],
        "items": items,
        "page": page_number,
        "page_count": page_count,
        "notice": notice,
    }
    return JSONResponse(value, headers=PAGE_HEADERS)


__all__ = ["router"]
