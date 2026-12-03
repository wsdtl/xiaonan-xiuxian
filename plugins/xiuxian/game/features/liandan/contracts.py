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
from plugins.xiuxian.game.failure import Failure


class AlchemyFeatureError(RuntimeError, Failure):
    """炼丹玩法无法完成请求。"""

    def __init__(
        self,
        detail: str = "",
        *,
        reason: str = "",
        player_text: str = "",
        limit: int = 0,
        name: str = "",
    ) -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.player_text = player_text
        self.limit = limit
        self.name = name

    def text(self) -> str:
        return self.player_text or "暂时无法完成该操作,请稍后再试."


AlchemyKind = Literal["overview", "recipes", "completed", "preview"]


@dataclass(frozen=True)
class AlchemyEntry:
    """一次炼丹根命令的结果；分支与参数合规由玩法判定。"""

    kind: AlchemyKind
    overview: AlchemyOverview | None = None
    preview: AlchemyPreview | None = None
    result: AlchemyResult | None = None
    recipes: AlchemyRecipeList | None = None
    spirit_stone_unit: str = ""
    minimum_grade_names: tuple[str, ...] = ()


__all__ = [
    "AlchemyEntry",
    "AlchemyFeatureError",
    "AlchemyOverview",
    "AlchemyPreview",
    "AlchemyRecipeList",
    "AlchemyResult",
    "AlchemyMaterial",
]
