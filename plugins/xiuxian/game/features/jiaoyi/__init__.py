"""地点交易玩法微服务。"""

from plugins.xiuxian.game.core.trade import (
    TradeOverview,
    TradePage,
    TradeProduct,
    TradePurchaseCommand,
    TradePurchaseResult,
)

from .contracts import TradeFeatureError
from .service import TradeFeature

from plugins.xiuxian.game.core.trade import (
    CategoryMissing,
    PurchaseSyntax,
    TradeError,
    TradeFailure,
    TradeUnknown,
)

__all__ = [
    "CategoryMissing",
    "PurchaseSyntax",
    "TradeError",
    "TradeFailure",
    "TradeUnknown",

    "TradeFeature",
    "TradeFeatureError",
    "TradeOverview",
    "TradePage",
    "TradeProduct",
    "TradePurchaseCommand",
    "TradePurchaseResult",
]
