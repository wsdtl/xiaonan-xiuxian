"""血脉玩法微服务。"""

from .contracts import (
    GenealogyEntry,
    GenealogyQueryError,
    GenealogyView,
    SuccessionResult,
    XuemaiError,
)
from .service import XuemaiFeature

__all__ = [
    "GenealogyEntry",
    "GenealogyQueryError",
    "GenealogyView",
    "SuccessionResult",
    "XuemaiError",
    "XuemaiFeature",
]