"""炼丹查询、验药和开炉的玩法编排。"""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
from typing import TypeVar

from game.core.alchemy import (
    AlchemyOverview,
    AlchemyRecipeList,
    AlchemyPreview,
    AlchemyResult,
    AlchemyError,
    AlchemyMaterialError,
    AlchemyService,
)


from game.core.data import JsonDataService
from game.features.presentation import parse_item_ref

from .contracts import (
    AlchemyAction,
    AlchemyCopy,
    AlchemyEntry,
    AlchemyFeatureError,
)
from .presentation import actions, load_presentation

_Result = TypeVar("_Result")


class AlchemyFeature:
    """只编排炼丹核心与 JSON 展示，不拥有玩家状态。"""

    def __init__(self, data: JsonDataService, alchemy: AlchemyService) -> None:
        self._data = data
        self._alchemy = alchemy
        self._copy: AlchemyCopy | None = None
        self._buttons: tuple[Mapping[str, str], ...] = ()

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("炼丹玩法已经初始化")
        if not self._alchemy.status().initialized:
            raise RuntimeError("炼丹核心必须先于炼丹玩法启动")
        self._copy, self._buttons = load_presentation(self._data)

    def copy(self) -> AlchemyCopy:
        if self._copy is None:
            raise RuntimeError("炼丹玩法尚未初始化")
        return self._copy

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
        categories = {"恢复丹", "战丹", "突破丹", "特殊丹"}
        if parts[0] in categories and len(parts) <= 2:
            page = self._page_number(parts[1]) if len(parts) == 2 else 1
            return AlchemyEntry(
                "recipes", recipes=await self.recipes(game_user_id, parts[0], page)
            )
        return await self._finish(
            game_user_id, "", parse_item_ref(query), 1, allow_refine=False, catalog=True
        )

    def _direct(self, query: str) -> tuple[object, int]:
        parts = str(query or "").strip().split()
        quantity = 1
        if len(parts) > 1 and parts[-1].isdecimal():
            quantity = int(parts[-1])
            parts = parts[:-1]
        if not parts:
            raise ValueError("缺少丹药名")
        return parse_item_ref(" ".join(parts)), quantity

    def _page_number(self, value: str) -> int:
        if not value.isdecimal():
            raise ValueError("写法：炼丹目录 [类别] [页码]")
        page = int(value)
        if page < 1:
            raise ValueError("写法：炼丹目录 [类别] [页码]")
        return page

    async def _finish(
        self,
        game_user_id: str,
        request_id: str,
        ref: object,
        quantity: int,
        *,
        allow_refine: bool = True,
        catalog: bool = False,
    ) -> AlchemyEntry:
        item = str(getattr(ref, "item"))
        # 最终品级由定向材料水桶决定；这里的黄品只是核心 API 的临时值。
        if allow_refine:
            try:
                result = await self._alchemy.refine(game_user_id, request_id, item, "黄品", quantity)
            except AlchemyMaterialError:
                pass
            except AlchemyError as exc:
                raise AlchemyFeatureError(str(exc)) from exc
            else:
                return AlchemyEntry("completed", result=result)
        preview = await self.preview(game_user_id, item, "黄品", quantity)
        return AlchemyEntry("preview", preview=preview, catalog=catalog)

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

    def format_actions(self) -> tuple[object, ...]:
        """格式错误页的动作：只有「查看帮助」——完整用法在帮助组件里，不在错误里铺。"""

        return actions(self._buttons, "格式", set())

    def overview_actions(self) -> tuple[AlchemyAction, ...]:
        return actions(self._buttons, "总览", set())

    def list_actions(self, value: AlchemyRecipeList) -> tuple[AlchemyAction, ...]:
        conditions = set()
        if value.page > 1:
            conditions.add("有上一页")
        if value.page < value.page_count:
            conditions.add("有下一页")
        result: list[AlchemyAction] = []
        for condition, page in (
            ("有上一页", value.page - 1),
            ("有下一页", value.page + 1),
        ):
            if condition in conditions:
                result.extend(
                    actions(
                        self._buttons,
                        "列表",
                        {condition},
                        {"分类": value.category, "页码": page},
                    )
                )
        return tuple(result)

    def preview_actions(self, value: AlchemyPreview) -> tuple[AlchemyAction, ...]:
        return actions(
            self._buttons,
            "预览",
            {"可以炼丹"} if value.can_refine else set(),
            {"丹药": value.recipe.medicine_name, "品级": value.medicine_grade_name},
        )

    def completed_actions(self) -> tuple[AlchemyAction, ...]:
        return actions(self._buttons, "完成", set())

    @staticmethod
    async def _call(awaitable: Awaitable[_Result]) -> _Result:
        try:
            return await awaitable
        except AlchemyError as exc:
            raise AlchemyFeatureError(str(exc)) from exc


__all__ = ["AlchemyFeature"]
