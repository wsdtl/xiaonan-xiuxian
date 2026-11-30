"""地点交易核心微服务。"""

from .contracts import (
    TradeCategorySummary,
    TradeConflictError,
    TradeError,
    TradeOverview,
    TradePage,
    TradeProduct,
    TradePurchaseCommand,
    TradePurchaseResult,
    TradeStatus,
)
from .service import TradeService

from .failures import CategoryMissing, PageInvalid, PurchaseSyntax, QuerySyntax, TradeFailure, TradeUnknown

__all__ = [
    "CategoryMissing",
    "PageInvalid",
    "PurchaseSyntax",
    "QuerySyntax",
    "TradeFailure",
    "TradeUnknown",

    "TradeCategorySummary",
    "TradeConflictError",
    "TradeError",
    "TradeOverview",
    "TradePage",
    "TradeProduct",
    "TradePurchaseCommand",
    "TradePurchaseResult",
    "TradeService",
    "TradeStatus",
]
