"""第三个公共核心微服务：资源池抽取。"""

from .contracts import (
    ALLOW_REPEATS,
)
from .contracts import (
    EXPAND_DEDUPLICATED,
)
from .contracts import (
    PoolEntry,
)
from .contracts import (
    PoolRequest,
)
from .contracts import (
    PoolResult,
)
from .contracts import (
    PoolStatus,
)
from .service import PoolService
from .selection import inverse_weighted_sample

__all__ = [
    "ALLOW_REPEATS",
    "EXPAND_DEDUPLICATED",
    "PoolEntry",
    "PoolRequest",
    "PoolResult",
    "PoolService",
    "PoolStatus",
    "inverse_weighted_sample",
]
