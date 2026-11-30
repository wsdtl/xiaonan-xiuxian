"""宗门万珍殿玩法微服务。"""

from plugins.xiuxian.game.core.sect_assets import SectAssetFailure

from .contracts import (
    WanzhenAction,
    WanzhenFeatureError,
    WanzhenLookupError,
    WanzhenOwnProduct,
    WanzhenPage,
    WanzhenTransferResult,
)
from .service import WanzhenFeature

from .failures import WanzhenFailure, WanzhenUnknown

__all__ = [
    "SectAssetFailure",
    "WanzhenFailure",
    "WanzhenUnknown",
    "WanzhenAction",
    "WanzhenFeature",
    "WanzhenFeatureError",
    "WanzhenLookupError",
    "WanzhenOwnProduct",
    "WanzhenPage",
    "WanzhenTransferResult",
]
