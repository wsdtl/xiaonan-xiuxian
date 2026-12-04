"""炼器查询、审材与开炉的玩法编排。"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from plugins.xiuxian.game.core.asset import AssetService
from ...core.service_base import InitializedService
from plugins.xiuxian.game.core.forging import (
    ForgingError,
    ForgingMaterialError,
    ForgingLawList,
    ForgingOverview,
    ForgingPreview,
    ForgingResult,
    ForgingService,
)

from .contracts import ForgingEntry, ForgingFeatureError

_Result = TypeVar("_Result")


class ForgingFeature(InitializedService):
    """编排器律查阅、预览与炼制。"""

    def __init__(self, forging: ForgingService, asset: AssetService) -> None:
        super().__init__(
            "炼器玩法尚未初始化",
            "炼器玩法已经初始化",
        )
        self._forging = forging
        self._asset = asset

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._forging.status().initialized:
            raise RuntimeError("炼器核心必须先于炼器玩法启动")
        self._initialized = True

    async def enter_direct(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> ForgingEntry:
        """解析直接炼器；分支与参数合规只由本玩法判定。"""

        query = str(raw_message or "").strip()
        if not query:
            return ForgingEntry("overview", overview=await self.overview(game_user_id))
        identifier, quantity = self._direct(query)
        try:
            result = await self._forging.forge(game_user_id, request_id, identifier, quantity)
        except ForgingMaterialError:
            return ForgingEntry(
                "preview",
                preview=await self.preview(game_user_id, identifier, quantity),
                spirit_stone_unit=self._asset.spirit_stone_unit_grade_name(),
            )
        except ForgingError as exc:
            raise self._failure(exc) from exc
        return ForgingEntry("completed", result=result)

    async def enter_catalog(self, game_user_id: str, raw_message: str) -> ForgingEntry:
        """解析炼器目录；器阶与单条预览由本玩法判定。"""

        query = str(raw_message or "").strip()
        if not query:
            return ForgingEntry("overview", overview=await self.overview(game_user_id))
        if query in self._forging.law_stages():
            return ForgingEntry("law_list", laws=await self.laws(game_user_id, query))
        preview = await self.preview(game_user_id, query)
        grade_ids = tuple(str(row.get("最低品级") or "").strip() for row in preview.law.materials)
        material_names = []
        for row in preview.law.materials:
            item_id = str(row.get("编号") or "")
            material_names.append(self.material_name(item_id) if item_id else str(row["类别"]))
        return ForgingEntry(
            "preview",
            preview=preview,
            spirit_stone_unit=self._asset.spirit_stone_unit_grade_name(),
            minimum_grade_names=tuple(self._asset.grade(grade).name if grade else "" for grade in grade_ids),
            material_names=tuple(material_names),
        )

    def _direct(self, query: str) -> tuple[str, int]:
        parts = str(query or "").strip().split()
        quantity = 1
        if len(parts) > 1 and parts[-1].isdecimal():
            try:
                quantity = int(parts[-1])
            except ValueError as exc:
                raise ForgingFeatureError(reason="数量无效", player_text="炼制数量必须是正整数.") from exc
            parts = parts[:-1]
        if not parts:
            raise ForgingFeatureError(reason="物品格式", player_text="物品写法有误,请核对名称,品级或编号.")
        return " ".join(parts), quantity

    async def overview(self, game_user_id: str) -> ForgingOverview:
        return await self._call(self._forging.overview(game_user_id))

    async def laws(self, game_user_id: str, stage: str) -> ForgingLawList:
        return await self._call(self._forging.list_laws(game_user_id, stage))

    def material_name(self, item_id: str) -> str:
        return self._forging.material_name(item_id)

    async def preview(
        self, game_user_id: str, identifier: str, quantity: int = 1
    ) -> ForgingPreview:
        return await self._call(
            self._forging.preview(game_user_id, identifier, quantity)
        )

    async def forge(
        self, game_user_id: str, request_id: str, identifier: str, quantity: int = 1
    ) -> ForgingResult:
        return await self._call(
            self._forging.forge(game_user_id, request_id, identifier, quantity)
        )

    async def _call(self, awaitable: Awaitable[_Result]) -> _Result:
        try:
            return await awaitable
        except ForgingError as exc:
            raise self._failure(exc) from exc


    @staticmethod
    def _failure(error: ForgingError) -> ForgingFeatureError:
        return ForgingFeatureError(
            str(error), reason=error.reason, name=error.name, player_text=error.player_text,
        )


__all__ = ["ForgingFeature"]
