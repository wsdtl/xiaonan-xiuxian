"""炼丹查询、验药和开炉的玩法编排。"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.alchemy import (
    AlchemyOverview,
    AlchemyRecipeList,
    AlchemyPreview,
    AlchemyResult,
    AlchemyError,
    AlchemyMaterialError,
    AlchemyService,
)
from plugins.xiuxian.game.item_reference import ItemRef, ItemRefError, parse_item_ref
from ...core.service_base import InitializedService

from .contracts import AlchemyEntry, AlchemyFeatureError

_Result = TypeVar("_Result")


class AlchemyFeature(InitializedService):
    """编排炼丹查阅、预览与炼制。"""

    def __init__(self, alchemy: AlchemyService, asset: AssetService) -> None:
        super().__init__(
            "炼丹玩法尚未初始化",
            "炼丹玩法已经初始化",
        )
        self._alchemy = alchemy
        self._asset = asset

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._alchemy.status().initialized:
            raise RuntimeError("炼丹核心必须先于炼丹玩法启动")
        self._initialized = True

    async def enter_direct(
        self, game_user_id: str, request_id: str, raw_message: str
    ) -> AlchemyEntry:
        """解析直接炼丹；分支与参数合规只由本玩法判定。"""

        query = str(raw_message or "").strip()
        if not query:
            return AlchemyEntry("overview", overview=await self.overview(game_user_id))
        ref, quantity = self._direct(query)
        return await self._finish(game_user_id, request_id, ref, quantity)

    async def enter_catalog(self, game_user_id: str, raw_message: str) -> AlchemyEntry:
        """解析炼丹目录；类别、页码与单条预览由本玩法判定。"""

        query = str(raw_message or "").strip()
        if not query:
            return AlchemyEntry("overview", overview=await self.overview(game_user_id))
        parts = query.split()
        if parts[0] in self._alchemy.categories() and len(parts) <= 2:
            page = self._page_number(parts[1]) if len(parts) == 2 else 1
            return AlchemyEntry(
                "recipes", recipes=await self.recipes(game_user_id, parts[0], page)
            )
        return await self._finish(
            game_user_id, "", self._parse_item(query), 1, allow_refine=False
        )

    def _direct(self, query: str) -> tuple[ItemRef, int]:
        parts = str(query or "").strip().split()
        quantity = 1
        if len(parts) > 1 and parts[-1].isdecimal():
            try:
                quantity = int(parts[-1])
            except ValueError as exc:
                raise AlchemyFeatureError(reason="数量无效", player_text="炼制数量必须是正整数.") from exc
            parts = parts[:-1]
        if not parts:
            raise AlchemyFeatureError(reason="物品格式", player_text="物品写法有误,请核对名称,品级或编号.")
        return self._parse_item(" ".join(parts)), quantity

    @staticmethod
    def _parse_item(query: str) -> ItemRef:
        try:
            return parse_item_ref(query)
        except ItemRefError as exc:
            raise AlchemyFeatureError(
                str(exc), reason="物品格式",
                player_text="物品写法有误,请核对名称,品级或编号.",
            ) from exc

    def _page_number(self, value: str) -> int:
        if not value.isdecimal():
            raise AlchemyFeatureError(reason="页码无效", player_text="页码必须是正整数.")
        try:
            page = int(value)
        except ValueError as exc:
            raise AlchemyFeatureError(reason="页码无效", player_text="页码必须是正整数.") from exc
        if page < 1:
            raise AlchemyFeatureError(reason="页码无效", player_text="页码必须是正整数.")
        return page

    async def _finish(
        self,
        game_user_id: str,
        request_id: str,
        ref: object,
        quantity: int,
        *,
        allow_refine: bool = True,
    ) -> AlchemyEntry:
        item = str(getattr(ref, "item"))
        # 最终品级由定向材料水桶决定；这里的黄品只是核心 API 的临时值。
        if allow_refine:
            try:
                result = await self._alchemy.refine(game_user_id, request_id, item, "黄品", quantity)
            except AlchemyMaterialError:
                pass
            except AlchemyError as exc:
                raise self._failure(exc) from exc
            else:
                return AlchemyEntry("completed", result=result)
        preview = await self.preview(game_user_id, item, "黄品", quantity)
        grade_ids = tuple(str(row.get("最低品级") or "").strip() for row in preview.recipe.materials) if not allow_refine else ()
        return AlchemyEntry(
            "preview",
            preview=preview,
            spirit_stone_unit=self._asset.spirit_stone_unit_grade_name(),
            minimum_grade_names=tuple(self._asset.grade(grade).name if grade else "" for grade in grade_ids),
        )

    async def overview(self, game_user_id: str) -> AlchemyOverview:
        return await self._call(self._alchemy.overview(game_user_id))

    async def recipes(
        self, game_user_id: str, category: str, page: int = 1
    ) -> AlchemyRecipeList:
        return await self._call(
            self._alchemy.list_recipes(game_user_id, category, page)
        )

    async def preview(
        self,
        game_user_id: str,
        identifier: str,
        grade_name: str = "黄品",
        quantity: int = 1,
    ) -> AlchemyPreview:
        return await self._call(
            self._alchemy.preview(game_user_id, identifier, grade_name, quantity)
        )

    async def refine(
        self,
        game_user_id: str,
        request_id: str,
        identifier: str,
        grade_name: str = "黄品",
        quantity: int = 1,
    ) -> AlchemyResult:
        return await self._call(
            self._alchemy.refine(
                game_user_id, request_id, identifier, grade_name, quantity
            )
        )

    async def _call(self, awaitable: Awaitable[_Result]) -> _Result:
        try:
            return await awaitable
        except AlchemyError as exc:
            raise self._failure(exc) from exc


    @staticmethod
    def _failure(error: AlchemyError) -> AlchemyFeatureError:
        return AlchemyFeatureError(
            str(error), reason=error.reason, name=error.name, player_text=error.player_text,
            limit=error.limit,
        )


__all__ = ["AlchemyFeature"]
