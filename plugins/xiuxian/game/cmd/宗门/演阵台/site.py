"""按网页公开范围提供演阵台目录与只读预览；查询失败走工具错误。"""

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse
from launch import logger

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.core.sect_facilities import SectFormationPreview
from plugins.xiuxian.game.features.zongmen_sheshi import SectFacilityFeatureError
from plugins.xiuxian.game.paths import static_path
from plugins.xiuxian.game.web.pages import page_path

from ...site import (
    static_html,
    PAGE_HEADERS,
    failure,
    page_text,
    select_public_scope,
)
from ...presentation import formation_stat_values

router = APIRouter(prefix=page_path("lianzhen"))

_LABELS = ("标题", "说明", "挑人", "阵法", "品级", "三相", "算一算", "命令", "结果")
_TEXT_KEYS = (
    *_LABELS, "阵核", "承载", "冲击", "节点", "辅材倍数", "身份", "消耗", "类别", "名称", "编号",
    "数量", "范围未公开", "查询失败",
)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def lianzhen_page() -> HTMLResponse:
    return static_html(static_path("tool", "lianzhen", "index.html"))


@router.get("/data")
async def lianzhen_data(scope: str = "") -> JSONResponse:
    text = page_text("演阵台", _TEXT_KEYS)
    services = current_game_services()
    feature = services.features.zongmen_sheshi
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    game_user_id, scopes = selection.user, selection.choices
    if not game_user_id and scopes:
        return failure(text("范围未公开"))
    if not game_user_id:
        return JSONResponse(
            {
                "scopes": [],
                "scope": "",
                "ui": {},
                "grades": [],
                "can_preview": False,
                "formations": [],
                "notice": "",
            },
            headers=PAGE_HEADERS,
        )
    ui = {
        **{key: text(key) for key in _LABELS},
        **{key: text(key) for key in ("阵核", "承载", "冲击", "节点", "辅材倍数", "身份", "消耗")},
    }
    value: dict[str, object] = {
        "scopes": scopes,
        "scope": "user:" + game_user_id,
        "ui": ui,
        "grades": list(feature.grades()),
        "can_preview": False,
        "formations": [
            {"id": row_id, "name": name} for row_id, name in feature.formation_catalog()
        ],
        "notice": "",
    }
    try:
        listed = await feature.page("炼阵", game_user_id)
        entries = list(listed.entries)
        for page in range(2, listed.page_count + 1):
            entries.extend((await feature.page("炼阵", game_user_id, page=page)).entries)
        value["can_preview"] = True
        if entries:
            value["formations"] = [
                {
                    "id": row.content_id,
                    "name": row.name,
                    "detail": list(row.core_names),
                }
                for row in entries
            ]
    except LocationMissingError:
        value["notice"] = "location_missing"
    except Exception:
        logger.exception("演阵台目录查询失败: 用户 {}", game_user_id)
        return failure(text("查询失败"))
    return JSONResponse(value, headers=PAGE_HEADERS)


@router.get("/preview")
async def lianzhen_preview(
    scope: str = "",
    identifier: str = "",
    grade: str = "",
    shoubao: int = 0,
    lingkuang: int = 0,
    lingzhi: int = 0,
) -> JSONResponse:
    text = page_text("演阵台", _TEXT_KEYS)
    services = current_game_services()
    feature = services.features.zongmen_sheshi
    selection = select_public_scope(scope, await services.features.wangye.scopes())
    game_user_id, scopes = selection.user, selection.choices
    if not game_user_id:
        return failure(text("范围未公开") if scopes else "no_public")
    custom = grade == feature.formation_investment_grade() or any((shoubao, lingkuang, lingzhi))
    investments = {"兽宝": shoubao, "灵矿": lingkuang, "灵植": lingzhi} if custom else None
    try:
        value = await feature.preview("炼阵", game_user_id, identifier, grade, investments)
    except LocationMissingError:
        return JSONResponse({"notice": "location_missing"}, headers=PAGE_HEADERS)
    except Exception as exc:
        logger.exception("演阵台预览查询失败: 用户 {}", game_user_id)
        return failure(text("查询失败"))
    assessment = value.assessment
    command = f"演阵台 {assessment.grade_name}{assessment.formation.formation_id}"
    if investments is not None:
        command += f" {shoubao} {lingkuang} {lingzhi}"
    return JSONResponse(
        {
            "notice": "",
            "preview": _formation_view(value),
            "command": command,
        },
        headers=PAGE_HEADERS,
    )


def _core_values(names: tuple[str, ...]) -> list[dict[str, object]]:
    return [{"名称": name, "有前项": index > 0} for index, name in enumerate(names)]


def _formation_view(value: SectFormationPreview) -> dict[str, object]:
    text = page_text("演阵台", _TEXT_KEYS)
    labels = {
        key: text(key)
        for key in (
            "标题", "阵法", "品级", "阵核", "承载", "冲击", "节点", "辅材倍数",
            "类别", "名称", "编号", "数量",
        )
    }
    page_pick = labels.__getitem__
    assessment = value.assessment
    formation = assessment.formation
    stats = formation_stat_values(assessment)
    return {
        "标题": page_pick("标题"),
        "字段": [
            {"键": page_pick("阵法"), "值": str(formation.formation_id)},
            {"键": page_pick("品级"), "值": str(assessment.grade_name)},
            {"键": page_pick("阵核"), "值": list(assessment.core_names)},
            {"键": page_pick("承载"), "值": stats["承载"]},
            {"键": page_pick("冲击"), "值": stats["冲击"]},
        ],
        "节点": stats["节点"],
        "传导": stats["传导"],
        "辅材": [
            {"名称": name, "倍率": format(multiplier, "g")}
            for name, multiplier in assessment.supplement_multipliers
        ],
        "身份": value.role,
        "消耗": int(value.spirit_stone_cost),
        "材料": [
            {
                page_pick("类别"): str(material.category),
                page_pick("名称"): str(material.name),
                page_pick("编号"): str(material.item_id),
                page_pick("品级"): str(material.grade_name),
                page_pick("数量"): int(material.quantity),
            }
            for material in assessment.materials
            if material is not None
        ],
    }


__all__ = ["router"]
