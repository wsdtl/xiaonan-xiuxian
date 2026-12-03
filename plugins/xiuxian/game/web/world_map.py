"""公开只读的晓楠星地图页面与数据接口。"""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from plugins.xiuxian.game.app import current_game_services

from ..pages import page_path
from .responses import PAGE_HEADERS


router = APIRouter(prefix=page_path("world_map"))



@router.get("/data", response_class=JSONResponse)
async def world_map_data() -> JSONResponse:
    snapshot = current_game_services().features.ditu.snapshot()
    return JSONResponse(asdict(snapshot), headers=PAGE_HEADERS)


__all__ = ["router"]
