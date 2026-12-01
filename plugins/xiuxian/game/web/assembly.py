"""匿名公开的方案编排接口；不提供任何玩家写入接口。"""
import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zhuangpei import (
    AssemblyCodeError,
    AssemblyFailure,
    ZhuangpeiFeatureError,
)
from .pages import page_path
from .responses import PAGE_HEADERS, failure, page_text, tool_page

router = APIRouter(prefix=page_path("assembly"))

_PAGE_LABELS = ("说明", "公开说明", "导入说明", "消耗说明", "全池说明", "槽位说明")
_ERROR_REASONS = (
    "清单未公开", "版本不支持", "类别无效", "条目无效", "品级无效", "槽位超限", "条目重复",
)
_PAGE_TEXT_KEYS = (
    *_PAGE_LABELS, *_ERROR_REASONS,
    "请求过长", "请求格式错误", "装配码无效", "方案无效", "查询失败",
)
_TEXT = page_text("装配台", _PAGE_TEXT_KEYS)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def assembly_page(request: Request) -> HTMLResponse:
    return tool_page(request, "assembly", "zhuangpei", stylesheet=True, layout="wide")


@router.get("/scopes")
async def assembly_scopes() -> JSONResponse:
    feature = current_game_services().features.zhuangpei
    try:
        return JSONResponse({"scopes": await feature.scopes()}, headers=PAGE_HEADERS)
    except ZhuangpeiFeatureError as exc:
        return _rejection(exc)


@router.get("/data")
async def assembly_data(scope: str = "all") -> JSONResponse:
    text = _TEXT
    feature = current_game_services().features.zhuangpei
    try:
        page = await feature.page(scope)
        page["ui"] = {key: text(key) for key in _PAGE_LABELS}
        return JSONResponse(page, headers=PAGE_HEADERS)
    except ZhuangpeiFeatureError as exc:
        return _rejection(exc)


@router.post("/scheme")
async def assembly_scheme(request: Request) -> JSONResponse:
    text = _TEXT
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
        detail = feature.content_page(section, content_id, grade)
        return JSONResponse(detail, headers=PAGE_HEADERS)
    except ZhuangpeiFeatureError as exc:
        return _rejection(exc)

def _rejection(error: ZhuangpeiFeatureError, *, code_request: bool = False) -> JSONResponse:
    if isinstance(error, AssemblyFailure):
        return failure(error.text())
    text = _TEXT
    if error.reason in _ERROR_REASONS:
        return failure(text(error.reason))
    if isinstance(error, AssemblyCodeError):
        return failure(text("装配码无效" if code_request else "方案无效"))
    logger.exception("装配台网页请求失败")
    return failure(text("查询失败"))
