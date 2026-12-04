"""修仙插件的公开 HTTP 路由装配。"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from plugins.xiuxian.game.app import current_game_services

from .data_routes import DATA_ROUTERS

router = APIRouter()
for data_router in DATA_ROUTERS:
    router.include_router(data_router)


@router.get("/public-scopes", response_class=JSONResponse)
async def public_scopes() -> JSONResponse:
    scopes = await current_game_services().features.wangye.scopes()
    return JSONResponse(
        {"scopes": [{"id": "user:" + item.game_user_id, "name": item.name} for item in scopes]},
        headers={"Cache-Control": "no-store"},
    )


__all__ = ["router"]
