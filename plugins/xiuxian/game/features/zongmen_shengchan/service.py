"""宗门资源生产入口编排。"""

from __future__ import annotations

from plugins.xiuxian.game.core.sect_production import (
    SectProductionView,
    SectProductionResult,
    SectProductionError,
    SectProductionService,
)

from .contracts import SectProductionEntry
from .failures import (
    AlreadyStarted, FormatError, NotMember, NotStarted, ParkOnly, ProductionRequestConflict, ProductionStateChanged, ProductionUnknown, StateLimited, TerrainEmpty, TerrainNotSelectable, TerrainUnknown,
)


class SectProductionFeatureError(RuntimeError):
    """宗门资源生产玩法无法完成当前请求。"""

    def __init__(self, detail: str = "", *, reason: str = "") -> None:
        super().__init__(detail)
        self.reason = reason


class SectProductionFeature:
    def __init__(self, production: SectProductionService) -> None:
        self._production = production

    def terrain_options(self, kind: str) -> tuple[str, ...]:
        """该设施可选的地形（不需要宗门身份，页面据此把菜单摆出来）。"""

        for facility in self._production.status().facilities:
            if facility.kind == str(kind or "").strip():
                return facility.terrain_options
        return ()

    async def enter(
        self, kind: str, game_user_id: str, request_id: str, query: str
    ) -> SectProductionEntry:
        """解析资源设施根命令；分支与参数合规只由本玩法判定。"""

        args = str(query or "").split()
        if not args:
            return SectProductionEntry("view", view=await self.view(kind, game_user_id))
        if args == ["开启"]:
            return SectProductionEntry(
                "started", result=await self.start(kind, game_user_id, request_id)
            )
        if args == ["收取"]:
            return SectProductionEntry(
                "collected", result=await self.collect(kind, game_user_id, request_id)
            )
        if args[0] == "选地形" and len(args) <= 2:
            if len(args) == 1:
                return SectProductionEntry(
                    "terrains", view=await self.view(kind, game_user_id)
                )
            return SectProductionEntry(
                "placed",
                result=await self.select_terrain(kind, game_user_id, request_id, args[1]),
            )
        if args == ["清地形"]:
            return SectProductionEntry(
                "placed",
                result=await self.clear_terrain(kind, game_user_id, request_id),
            )
        raise FormatError(kind)

    async def view(self, kind: str, game_user_id: str) -> SectProductionView:
        try:
            return await self._production.view(kind, game_user_id)
        except SectProductionError as exc:
            raise _production_failure(exc, kind) from exc

    async def collect(
        self, kind: str, game_user_id: str, request_id: str
    ) -> SectProductionResult:
        try:
            return await self._production.collect(kind, game_user_id, request_id, start=False)
        except SectProductionError as exc:
            raise _production_failure(exc, kind) from exc

    async def start(
        self, kind: str, game_user_id: str, request_id: str
    ) -> SectProductionResult:
        try:
            return await self._production.collect(kind, game_user_id, request_id, start=True)
        except SectProductionError as exc:
            raise _production_failure(exc, kind) from exc

    async def select_terrain(
        self, kind: str, game_user_id: str, request_id: str, terrain: str
    ) -> SectProductionResult:
        try:
            return await self._production.select_terrain(
                kind, game_user_id, request_id, terrain
            )
        except SectProductionError as exc:
            raise _production_failure(exc, kind) from exc

    async def clear_terrain(
        self, kind: str, game_user_id: str, request_id: str
    ) -> SectProductionResult:
        try:
            return await self._production.clear_terrain(kind, game_user_id, request_id)
        except SectProductionError as exc:
            raise _production_failure(exc, kind) from exc


def _production_failure(error: Exception, kind: str):
    reason = getattr(error, "reason", "")
    if reason == "未入宗门":
        return NotMember(kind)
    if reason == "园区限制":
        return ParkOnly(kind)
    if reason == "状态限制":
        return StateLimited(kind)
    if reason == "请求冲突":
        return ProductionRequestConflict(kind)
    if reason == "状态变化":
        return ProductionStateChanged(kind)
    if reason == "地形不可选":
        return TerrainNotSelectable(kind)
    if reason == "地形为空":
        return TerrainEmpty(kind)
    if reason == "地形未知":
        return TerrainUnknown(kind)
    if reason == "尚未开启":
        return NotStarted(kind)
    if reason == "已经开启":
        return AlreadyStarted(kind)
    return ProductionUnknown(kind)


__all__ = ["SectProductionFeature", "SectProductionFeatureError"]
