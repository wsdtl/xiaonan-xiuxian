"""炼器玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.forging import (
    ForgingLawList,
    ForgingOverview,
    ForgingPreview,
    ForgingResult,
)
from plugins.xiuxian.game.core.forging import ForgingMaterial
from plugins.xiuxian.game.failure import Failure


class ForgingFeatureError(RuntimeError, Failure):
    """炼器玩法无法完成请求。"""

    def __init__(
        self,
        detail: str = "",
        *,
        reason: str = "",
        player_text: str = "",
        name: str = "",
    ) -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.player_text = player_text
        self.name = name

    def text(self) -> str:
        return self.player_text or "暂时无法完成该操作,请稍后再试."


ForgingKind = Literal["overview", "preview", "completed", "law_list"]


@dataclass(frozen=True)
class ForgingEntry:
    """一次炼器根命令的结果；分支与参数合规由玩法判定。"""

    kind: ForgingKind
    overview: ForgingOverview | None = None
    preview: ForgingPreview | None = None
    result: ForgingResult | None = None
    laws: ForgingLawList | None = None
    spirit_stone_unit: str = ""
    minimum_grade_names: tuple[str, ...] = ()
    material_names: tuple[str, ...] = ()


__all__ = [
    "ForgingEntry",
    "ForgingFeatureError",
    "ForgingLawList",
    "ForgingOverview",
    "ForgingPreview",
    "ForgingResult",
    "ForgingMaterial",
]
