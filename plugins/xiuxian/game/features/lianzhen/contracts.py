"""炼阵玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.formation import FormationOverview, FormationPreview, FormationResult
from plugins.xiuxian.game.failure import Failure


class FormationCraftFeatureError(RuntimeError, Failure):
    """炼阵玩法无法完成请求。"""

    def __init__(
        self,
        detail: str = "",
        *,
        reason: str = "",
        player_text: str = "",
        limit: int = 0,
        name: str = "",
        grades: tuple[str, ...] = (),
        minimum: tuple[tuple[str, int], ...] = (),
    ) -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.player_text = player_text
        self.limit = limit
        self.name = name
        self.grades = grades
        self.minimum = minimum

    def text(self) -> str:
        return self.player_text or "暂时无法完成该操作,请稍后再试."


FormationKind = Literal["overview", "preview", "completed"]


@dataclass(frozen=True)
class FormationRequest:
    identifier: str
    grade: str
    investments: dict[str, int] | None = None


@dataclass(frozen=True)
class FormationEntry:
    """一次炼阵根命令的结果；分支与参数合规由玩法判定。"""

    kind: FormationKind
    overview: FormationOverview | None = None
    preview: FormationPreview | None = None
    result: FormationResult | None = None
    spirit_stone_unit: str = ""


__all__ = [
    "FormationCraftFeatureError",
    "FormationEntry",
    "FormationOverview",
    "FormationPreview",
    "FormationResult",
]
