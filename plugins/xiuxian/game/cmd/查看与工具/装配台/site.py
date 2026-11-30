"""匿名公开的方案编排接口；不提供任何玩家写入接口。"""
import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zhuangpei import AssemblyCodeError, ZhuangpeiFeatureError
from plugins.xiuxian.game.features.zhuangpei.failures import AssemblyFailure
from plugins.xiuxian.game.paths import static_path
from plugins.xiuxian.game.web.pages import page_path

from ...site import PAGE_HEADERS, failure, page_text, static_html
from plugins.xiuxian.game.core.combat.card_text import card_lines

router = APIRouter(prefix=page_path("assembly"))

_PAGE_LABELS = ("说明", "公开说明", "导入说明", "消耗说明")
_ERROR_REASONS = (
    "清单未公开", "版本不支持", "类别无效", "条目无效", "品级无效", "槽位超限", "条目重复",
)
_PAGE_TEXT_KEYS = (
    *_PAGE_LABELS, *_ERROR_REASONS,
    "请求过长", "请求格式错误", "装配码无效", "方案无效", "查询失败",
)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def assembly_page() -> HTMLResponse:
    return static_html(static_path("tool", "zhuangpei", "index.html"))


@router.get("/data")
async def assembly_data(scope: str = "all") -> JSONResponse:
    text = page_text("装配台", _PAGE_TEXT_KEYS)
    feature = current_game_services().features.zhuangpei
    try:
        page = await feature.page(scope)
        page["ui"] = {key: text(key) for key in _PAGE_LABELS}
        return JSONResponse(page, headers=PAGE_HEADERS)
    except ZhuangpeiFeatureError as exc:
        return _rejection(exc)


@router.post("/scheme")
async def assembly_scheme(request: Request) -> JSONResponse:
    text = page_text("装配台", _PAGE_TEXT_KEYS)
    # 流式限长，也约束不带 Content-Length 的请求；只计算公开方案，不写存档。
    feature = current_game_services().features.zhuangpei
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 32768:
            return failure(text("请求过长"), 413)
        raw.extend(chunk)
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        return failure(text("请求格式错误"))
    if not isinstance(body, dict) or set(body) not in ({"code"}, {"build"}):
        return failure(text("请求格式错误"))
    try:
        value = feature.open_code(body["code"]) if "code" in body else feature.scheme(body["build"])
        return JSONResponse(value, headers=PAGE_HEADERS)
    except ZhuangpeiFeatureError as exc:
        return _rejection(exc, code_request="code" in body)


@router.get("/content")
async def assembly_content(section: str, content_id: str, grade: str = "") -> JSONResponse:
    feature = current_game_services().features.zhuangpei
    try:
        detail = feature.detail(section, content_id, grade)
        lines = card_lines(detail.pop("card_sections"), show_observer=False)
        multiplier = detail.pop("grade_multiplier")
        return JSONResponse({**detail, "lines": lines, "grade_multiplier": float(multiplier) if multiplier is not None else None}, headers=PAGE_HEADERS)
    except ZhuangpeiFeatureError as exc:
        return _rejection(exc)

def _rejection(error: ZhuangpeiFeatureError, *, code_request: bool = False) -> JSONResponse:
    if isinstance(error, AssemblyFailure):
        return failure(error.text())
    text = page_text("装配台", _PAGE_TEXT_KEYS)
    if error.reason in _ERROR_REASONS:
        return failure(text(error.reason))
    if isinstance(error, AssemblyCodeError):
        return failure(text("装配码无效" if code_request else "方案无效"))
    logger.exception("装配台网页请求失败")
    return failure(text("查询失败"))
