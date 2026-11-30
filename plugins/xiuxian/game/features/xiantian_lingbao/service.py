"""先天灵宝查看与单槽执掌事务。"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    StateConflictError,
    TransactionCommand,
)
from plugins.xiuxian.game.core.innate_treasure import InnateTreasureError, InnateTreasureService

from .failures import PageInvalid, PageOutOfRange, TreasureUnknown
from .contracts import (
    InnateTreasureEquipRequest,
    InnateTreasureEquipResult,
    InnateTreasureFeatureConflictError,
    InnateTreasureFeatureError,
    InnateTreasureView,
)


class InnateTreasureFeature:
    """只编排灵宝核心，不复制收藏和槽位状态。"""

    def __init__(
        self,
        treasures: InnateTreasureService,
        database: DatabaseService,
    ) -> None:
        self._treasures = treasures
        self._database = database
        self._initialized = False
        self._page_limit = 0

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("先天灵宝玩法微服务已经初始化")
        if not self._treasures.status().initialized:
            raise RuntimeError("先天灵宝核心必须先于玩法微服务启动")
        if not self._database.status().initialized:
            raise RuntimeError("数据库核心必须先于先天灵宝玩法启动")
        self._page_limit = self._treasures.status().page_limit
        self._initialized = True

    async def inspect_from_text(
        self, game_user_id: str, raw_page: str
    ) -> InnateTreasureView:
        """从原始页码文本查看；页码格式由本玩法判定。"""

        return await self.inspect(game_user_id, self._page_from_text(raw_page))

    async def catalog_from_text(self, raw_page: str) -> InnateTreasureView:
        return await self.catalog(self._page_from_text(raw_page))

    def _page_from_text(self, raw_page: str) -> int:
        text = str(raw_page or "").strip()
        if text and not text.isdecimal():
            raise PageInvalid()
        return int(text or 1)

    async def inspect(self, game_user_id: str, page: int = 1) -> InnateTreasureView:
        self._require_initialized()
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise PageInvalid()
        try:
            collection = await self._treasures.collection(game_user_id)
        except InnateTreasureError as exc:
            raise TreasureUnknown() from exc
        page_count = max(
            1, (len(collection.owned) + self._page_limit - 1) // self._page_limit
        )
        if page > page_count:
            raise PageOutOfRange(page_count)
        start = (page - 1) * self._page_limit
        return InnateTreasureView(
            collection.active,
            collection.owned[start : start + self._page_limit],
            page,
            page_count,
            len(collection.owned),
        )

    async def catalog(self, page: int = 1) -> InnateTreasureView:
        """全部先天灵宝的谱（与"你有没有"无关）：每页 `_page_limit` 件。

        `inspect()` 列的是玩家自己的收藏；这一页列的是这个世界里**一共存在**哪些灵宝，
        所以没有灵宝的账号也能看到全谱——这正是委托方要的那一页。
        """
        self._require_initialized()
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise PageInvalid()
        everything = self._treasures.treasures()
        page_count = max(
            1, (len(everything) + self._page_limit - 1) // self._page_limit
        )
        if page > page_count:
            raise PageOutOfRange(page_count)
        start = (page - 1) * self._page_limit
        return InnateTreasureView(
            None,
            everything[start : start + self._page_limit],
            page,
            page_count,
            len(everything),
        )

    async def equip(
        self, request: InnateTreasureEquipRequest
    ) -> InnateTreasureEquipResult:
        self._require_initialized()
        def replay(committed):
            if (committed.receipt.business_type != "执掌先天灵宝"
                    or committed.payload.get("请求灵宝") != request.treasure):
                raise InnateTreasureFeatureConflictError("请求编号已经用于不同操作")
            treasure = self._treasures.resolve(str(committed.payload["先天灵宝编号"]))
            return InnateTreasureEquipResult(treasure, True)
        committed = await self._database.committed_transaction(
            request.game_user_id, request.request_id
        )
        if committed is not None:
            return replay(committed)
        try:
            plan = await self._treasures.plan_equip(
                request.game_user_id, request.treasure
            )
            if plan.operation is None:
                raise TreasureUnknown()
            receipt = await self._database.commit(
                TransactionCommand(
                    request.game_user_id,
                    request.request_id,
                    "执掌先天灵宝",
                    (plan.operation,),
                    {"先天灵宝编号": plan.treasure.treasure_id, "请求灵宝": request.treasure},
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            committed = await self._database.committed_transaction(request.game_user_id, request.request_id)
            if committed is not None:
                return replay(committed)
            raise InnateTreasureFeatureConflictError("灵宝谱已经变化,请重试") from exc
        except InnateTreasureError as exc:
            raise TreasureUnknown() from exc
        return InnateTreasureEquipResult(plan.treasure, receipt.replayed)

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("先天灵宝玩法微服务尚未初始化")


__all__ = ["InnateTreasureFeature"]
