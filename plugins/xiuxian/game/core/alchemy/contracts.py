"""炼丹规则与炼制事务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from plugins.xiuxian.game.core.world import CraftFacility


class AlchemyError(ValueError):
    """炼丹规则或请求无法完成。"""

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


class AlchemyUnavailableError(AlchemyError):
    """当前位置不能炼丹。"""


class AlchemyMaterialError(AlchemyError):
    """纳戒材料或灵石不足。"""


class AlchemyConflictError(AlchemyError):
    """提交时库存或请求状态发生冲突。"""


@dataclass(frozen=True)
class AlchemyStatus:
    initialized: bool
    recipe_count: int
    medicine_count: int
    facility_count: int
    beast_treasure_count: int


@dataclass(frozen=True)
class AlchemyRecipe:
    recipe_id: str
    name: str
    category: str
    medicine_id: str
    medicine_name: str
    materials: tuple[Mapping[str, object], ...] = ()
    no_grade: bool = False


@dataclass(frozen=True)
class AlchemyMaterial:
    item_id: str
    name: str
    grade_id: str
    grade_name: str
    role: str
    category: str
    relation: str
    quantity: int


@dataclass(frozen=True)
class AlchemyMissingMaterial:
    role: str
    requirement: str
    quantity: int


@dataclass(frozen=True)
class AlchemyAssessment:
    recipe: AlchemyRecipe
    medicine_grade_id: str
    medicine_grade_name: str
    materials: tuple[AlchemyMaterial, ...]
    missing_materials: tuple[AlchemyMissingMaterial, ...]
    can_refine: bool


@dataclass(frozen=True)
class AlchemyPreview:
    game_user_id: str
    location_name: str
    facility: CraftFacility | None
    recipe: AlchemyRecipe
    medicine_grade_id: str
    medicine_grade_name: str
    materials: tuple[AlchemyMaterial, ...]
    missing_materials: tuple[AlchemyMissingMaterial, ...]
    can_refine: bool
    quantity: int = 1
    spirit_stone_cost: int = 0


@dataclass(frozen=True)
class AlchemyRecipeEntry:
    recipe: AlchemyRecipe
    can_refine: bool
    missing_count: int


@dataclass(frozen=True)
class AlchemyOverview:
    game_user_id: str
    location_name: str
    facility: CraftFacility | None
    category_counts: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class AlchemyRecipeList:
    game_user_id: str
    location_name: str
    facility: CraftFacility | None
    category: str
    entries: tuple[AlchemyRecipeEntry, ...]
    page: int
    page_count: int


@dataclass(frozen=True)
class AlchemyTreasure:
    treasure_id: str
    name: str
    authority: str
    extra_output: int = 0
    returned_grade: str = ""
    returned_name: str = ""
    returned_quantity: int = 0
    historical_summary: str = ""


@dataclass(frozen=True)
class AlchemyResult:
    preview: AlchemyPreview
    quantity_before: int
    quantity_after: int
    replayed: bool
    treasure_activation: AlchemyTreasure | None = None


__all__ = [
    "AlchemyAssessment",
    "AlchemyConflictError",
    "AlchemyError",
    "AlchemyMaterial",
    "AlchemyMaterialError",
    "AlchemyMissingMaterial",
    "AlchemyOverview",
    "AlchemyPreview",
    "AlchemyRecipe",
    "AlchemyRecipeEntry",
    "AlchemyRecipeList",
    "AlchemyResult",
    "AlchemyStatus",
    "AlchemyUnavailableError",
]
