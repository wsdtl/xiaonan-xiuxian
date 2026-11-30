"""宗门资源生产玩法的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.sect_production import SectProductionResult, SectProductionView


SectProductionKind = Literal["view", "started", "collected", "terrains", "placed"]


@dataclass(frozen=True)
class SectProductionEntry:
    """一次资源设施根命令的结果；分支与参数合规由玩法判定。"""

    kind: SectProductionKind
    view: SectProductionView | None = None
    result: SectProductionResult | None = None


__all__ = ["SectProductionEntry"]
