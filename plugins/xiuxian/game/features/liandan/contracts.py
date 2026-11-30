"""炼丹玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.alchemy import (
    AlchemyOverview,
    AlchemyPreview,
    AlchemyRecipeList,
    AlchemyResult,
)
from plugins.xiuxian.game.core.alchemy import AlchemyMaterial


class AlchemyFeatureError(RuntimeError):
    """炼丹玩法无法完成请求。"""

    def __init__(
        self,
        detail: str = "",
        *,
        reason: str = "",
        limit: int = 0,
        name: str = "",
    ) -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.limit = limit
        self.name = name


AlchemyKind = Literal["overview", "recipes", "completed", "preview"]


@dataclass(frozen=True)
class AlchemyEntry:
    """一次炼丹根命令的结果；分支与参数合规由玩法判定。"""

    kind: AlchemyKind
    overview: AlchemyOverview | None = None
    preview: AlchemyPreview | None = None
    result: AlchemyResult | None = None
    recipes: AlchemyRecipeList | None = None


__all__ = [
    "AlchemyEntry",
    "AlchemyFeatureError",
    "AlchemyOverview",
    "AlchemyPreview",
    "AlchemyRecipeList",
    "AlchemyResult",
    "AlchemyMaterial",
]
