"""公开只读的晓楠星地图页面与数据接口。"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from plugins.xiuxian.game.app import current_game_services
from .pages import page_path

from .responses import PAGE_HEADERS, plugin_page


router = APIRouter(prefix=page_path("world_map"))


@router.get("", response_class=HTMLResponse, include_in_schema=False)
def world_map_page(request: Request) -> HTMLResponse:
    return plugin_page(
        request, "world_map", "world_map",
        stylesheets=("world-map/style.css",),
        modules=("world-map/app.js",),
        image_sources=("data:",),
    )


@router.get("/data", response_class=JSONResponse)
async def world_map_data() -> JSONResponse:
    snapshot = current_game_services().features.ditu.snapshot()
    return JSONResponse(asdict(snapshot), headers=PAGE_HEADERS)


__all__ = ["router"]
