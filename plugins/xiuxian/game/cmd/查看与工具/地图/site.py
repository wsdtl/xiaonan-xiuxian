"""公开只读的晓楠星地图页面与数据接口。"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.paths import static_path
from plugins.xiuxian.game.web.pages import page_path

from plugins.xiuxian.game.web.responses import PAGE_HEADERS, static_html


router = APIRouter(prefix=page_path("world_map"))
INDEX_HTML = static_path("world-map", "index.html")


@router.get("", response_class=HTMLResponse, include_in_schema=False)
async def world_map_page() -> HTMLResponse:
    return static_html(INDEX_HTML, image_sources=("data:",))


@router.get("/data", response_class=JSONResponse)
async def world_map_data() -> JSONResponse:
    snapshot = current_game_services().features.ditu.snapshot()
    return JSONResponse(asdict(snapshot), headers=PAGE_HEADERS)


__all__ = ["router"]
