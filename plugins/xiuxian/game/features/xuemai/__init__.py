"""血脉玩法微服务。"""

from .contracts import (
    GenealogyEntry,
    GenealogyQueryError,
    GenealogyView,
    SuccessionResult,
    XuemaiError,
)
from .service import XuemaiFeature

from .failures import BloodlineFailure, SuccessionUnknown

__all__ = [
    "BloodlineFailure",
    "SuccessionUnknown",
    "GenealogyEntry",
    "GenealogyQueryError",
    "GenealogyView",
    "SuccessionResult",
    "XuemaiError",
    "XuemaiFeature",
]