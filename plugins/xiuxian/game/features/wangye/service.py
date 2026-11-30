"""编排网页资源公开开关，公开事实由可见性核心提供。"""

from __future__ import annotations

from plugins.xiuxian.game.core.visibility import VisibilityService

from .contracts import WangyeScope


class WangyeFeature:
    def __init__(self, visibility: VisibilityService) -> None:
        self._visibility = visibility

    async def is_public(self, game_user_id: str) -> bool:
        return await self._visibility.is_public(game_user_id)

    async def scopes(self) -> list[WangyeScope]:
        """已公开的人。没人开就是空清单——页面据此显示「还没有人公开」。"""

        return [
            WangyeScope(scope.game_user_id, scope.name)
            for scope in await self._visibility.scopes()
        ]

    async def set_public(
        self, game_user_id: str, request_id: str, enabled: bool
    ) -> bool:
        """开或关。两个命令各管一头，所以这里收的是明确的目标状态，不是取反。"""

        return await self._visibility.set_public(game_user_id, request_id, enabled)



__all__ = ["WangyeFeature"]
