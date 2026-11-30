"""本宗芥子空间炼制设施的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from plugins.xiuxian.game.core.alchemy import AlchemyAssessment
from plugins.xiuxian.game.core.asset import AssetEntry
from plugins.xiuxian.game.core.sect import SectMember
from plugins.xiuxian.game.core.forging import ForgingAssessment
from plugins.xiuxian.game.core.formation import FormationAssessment
from plugins.xiuxian.game.core.sect_assets import ContributionTreasure
from plugins.xiuxian.game.core.world import CraftKind


class SectFacilityError(ValueError):
    """炼制规则或请求不成立。"""

    def __init__(
        self, detail: str = "", *, reason: str = "", limit: int = 0,
        available: int = 0, required: int = 0,
    ) -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.limit = limit
        self.available = available
        self.required = required


@dataclass(frozen=True)
class PageSlice:
    current: int
    page_count: int
    values: Sequence[object]


@dataclass(frozen=True)
class CraftRequest:
    user: str
    request: str
    kind: str
    identifier: str
    grade: str = ""
    investments: Mapping[str, int] | None = None


@dataclass(frozen=True)
class SectFacilityContext:
    member: SectMember
    entries: tuple[AssetEntry, ...]
    stones: int


@dataclass(frozen=True)
class SectFacility:
    facility_type: CraftKind
    name: str
    scope: str
    supported_grades: tuple[str, ...]


@dataclass(frozen=True)
class SectFacilityStatus:
    initialized: bool
    facilities: tuple[SectFacility, ...]


@dataclass(frozen=True)
class SectFacilityEntry:
    content_id: str
    name: str
    quantity: int
    available: bool
    core_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class SectFacilityPage:
    facility: SectFacility
    role: str
    spirit_stones: int
    section: str
    entries: tuple[SectFacilityEntry, ...]
    page: int = 1
    page_count: int = 1


@dataclass(frozen=True)
class SectForgingPreview:
    facility: SectFacility
    role: str
    spirit_stones: int
    spirit_stone_cost: int
    assessment: ForgingAssessment


@dataclass(frozen=True)
class SectAlchemyPreview:
    facility: SectFacility
    role: str
    spirit_stones: int
    spirit_stone_cost: int
    assessment: AlchemyAssessment


@dataclass(frozen=True)
class SectFormationPreview:
    facility: SectFacility
    role: str
    spirit_stones: int
    spirit_stone_cost: int
    assessment: FormationAssessment


@dataclass(frozen=True)
class SectCraftResult:
    facility: SectFacility
    product_id: str
    product_name: str
    grade_or_stage: str
    spirit_stone_cost: int
    spirit_stones_after: int
    contribution: int
    treasure_activation: ContributionTreasure | None
    replayed: bool


__all__ = [
    "SectAlchemyPreview",
    "SectCraftResult",
    "SectFacility",
    "SectFacilityEntry",
    "SectFacilityError",
    "SectFacilityPage",
    "SectFacilityStatus",
    "SectForgingPreview",
    "SectFormationPreview",
]
