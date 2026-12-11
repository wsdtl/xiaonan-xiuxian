"""修仙插件的公开范围查询。"""

from fastapi.responses import JSONResponse
from plugins.xiuxian.game.app import current_game_services


async def public_scopes() -> JSONResponse:
    scopes = await current_game_services().features.wangye.scopes()
    return JSONResponse(
        {"scopes": [{"id": "user:" + item.game_user_id, "name": item.name} for item in scopes]},
        headers={"Cache-Control": "no-store"},
    )


__all__ = ["public_scopes"]
