"""地点交易玩法微服务。"""

from plugins.xiuxian.game.core.trade import (
    TradeOverview,
    TradePage,
    TradeProduct,
    TradePurchaseCommand,
    TradePurchaseResult,
)
from plugins.xiuxian.game.core.trade import (
    CategoryMissing,
    PurchaseSyntax,
    TradeError,
    TradeFailure,
    TradeUnknown,
)

from .contracts import TradeFeatureError
from .purchase_text import purchase_command, purchase_reference
from .service import TradeFeature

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
    "purchase_command",
    "purchase_reference",
]
