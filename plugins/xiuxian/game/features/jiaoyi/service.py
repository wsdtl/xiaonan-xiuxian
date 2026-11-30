"""地点交易查询与购买编排。"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from plugins.xiuxian.game.core.trade import (
    TradeError,
    TradeOverview,
    TradePage,
    TradePurchaseCommand,
    TradePurchaseResult,
    TradeService,
)

from .contracts import TradeQueryEntry
from plugins.xiuxian.game.core.trade import PageInvalid, QuerySyntax

_Result = TypeVar("_Result")


class TradeFeature:
    """编排交易查询与购买。"""

    def __init__(self, trade: TradeService) -> None:
        if not trade.status().initialized:
            raise RuntimeError("交易核心必须先于交易玩法启动")
        self._trade = trade

    async def enter_query(self, game_user_id: str, raw_message: str) -> TradeQueryEntry:
        """解析交易查询根命令；分支与页码由本玩法判定。"""

        parts = str(raw_message or "").strip().split()
        if not parts:
            return TradeQueryEntry(
                "overview", overview=await self.overview(game_user_id)
            )
        if len(parts) > 2:
            raise QuerySyntax()
        page = 1
        if len(parts) == 2:
            try:
                page = int(parts[1]) if parts[1].isdecimal() else 0
            except ValueError as exc:
                raise PageInvalid() from exc
            if page < 1:
                raise PageInvalid()
        return TradeQueryEntry(
            "page", page=await self.page(game_user_id, parts[0], page)
        )

    async def overview(self, game_user_id: str) -> TradeOverview:
        return await self._call(self._trade.overview(game_user_id))

    async def page(self, game_user_id: str, category: str, page: int) -> TradePage:
        return await self._call(self._trade.page(game_user_id, category, page))

    async def purchase(self, command: TradePurchaseCommand) -> TradePurchaseResult:
        return await self._call(self._trade.purchase(command))

    @staticmethod
    async def _call(awaitable: Awaitable[_Result]) -> _Result:
        return await awaitable


__all__ = ["TradeFeature"]
