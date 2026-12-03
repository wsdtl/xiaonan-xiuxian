"""阵法炼制、待战和战斗快照的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

from plugins.xiuxian.game.core.database import StateMutation
from plugins.xiuxian.game.core.world import CraftFacility


def fixed_grade_text(unbounded_grade: str, fixed_grades: tuple[str, ...]) -> str:
    shown = ", ".join(fixed_grades)
    prefix = f"{shown}按固定配方炼制." if shown else "当前品级使用固定配方."
    return f"{prefix}只有{unbounded_grade}可以追加三相投入."


class FormationError(ValueError):
    """阵法规则或请求无法完成。"""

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


class FormationUnavailableError(FormationError):
    """当前炼制环境不支持指定阵法。"""


class FormationMaterialError(FormationError):
    """三相材料不足。"""


class FormationCandidate(NamedTuple):
    """一条候选项：显示名（带投入）＋ 两种命令写法各自的尾串 ＋ 一句 muted 说明。

    两种尾串是因为命令语法不同：`布阵`／`炼阵` 是「品级阵法名 + 三个投入数」，
    `演阵台` 是「阵法名 + 品级 + 三个投入数」。各命令取自己那一份，别互相猜。
    """

    label: str
    tail: str
    detail: str
    hall_tail: str = ""
    #: 条目键本身（如 05530007{兽宝=…}）——「布阵」没有投入位，靠它原样直中挑中那一件。
    key_tail: str = ""


class FormationChoiceError(FormationError):
    """阵藏里有多条同名阵法，需要玩家挑一件。

    `candidates` 是「显示名, 命令, 说明」三元组：命令层照它铺选择卡，点一下即精确选中。
    显示名里带投入，玩家才分得出同名同品级同灵宝的那几件。
    """

    def __init__(
        self, message: str, candidates: tuple[FormationCandidate, ...]
    ) -> None:
        super().__init__(message)
        self.candidates = candidates


class FormationConflictError(FormationError):
    """阵法提交时相关状态已经变化。"""


@dataclass(frozen=True)
class FormationStatus:
    initialized: bool
    formation_count: int
    facility_count: int
    fixed_grade_count: int
    unlimited_grade: str


@dataclass(frozen=True)
class FormationDefinition:
    formation_id: str
    name: str


@dataclass(frozen=True)
class FormationMaterial:
    category: str
    item_id: str
    name: str
    grade_id: str
    grade_name: str
    quantity: int


@dataclass(frozen=True)
class FormationRequirement:
    category: str
    required: int
    selected: int

    @property
    def missing(self) -> int:
        return max(0, self.required - self.selected)


@dataclass(frozen=True)
class FormationAssessment:
    formation: FormationDefinition
    grade_id: str
    grade_name: str
    materials: tuple[FormationMaterial, ...]
    requirements: tuple[FormationRequirement, ...]
    capacity: float
    impact: float
    nodes: int
    transmission: float
    can_form: bool
    core_names: tuple[str, ...] = ()
    supplement_multipliers: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True)
class FormationPreview:
    game_user_id: str
    location_name: str
    facility: CraftFacility | None
    formation: FormationDefinition
    grade_id: str
    grade_name: str
    request_text: str
    materials: tuple[FormationMaterial, ...]
    requirements: tuple[FormationRequirement, ...]
    capacity: float
    impact: float
    nodes: int
    transmission: float
    can_form: bool
    core_names: tuple[str, ...] = ()
    supplement_multipliers: tuple[tuple[str, float], ...] = ()
    spirit_stone_cost: int = 0


@dataclass(frozen=True)
class FormationEntry:
    formation: FormationDefinition


@dataclass(frozen=True)
class FormationOverview:
    game_user_id: str
    location_name: str
    facility: CraftFacility | None
    entries: tuple[FormationEntry, ...]
    page: int
    page_count: int


@dataclass(frozen=True)
class FormationTreasure:
    treasure_id: str
    name: str
    authority: str
    ratio: float | None = None
    material: str = ""
    historical_summary: str = ""


@dataclass(frozen=True)
class FormationResult:
    preview: FormationPreview
    reserve_key: str
    quantity_before: int
    quantity_after: int
    replayed: bool
    treasure_activation: FormationTreasure | None = None


@dataclass(frozen=True)
class FormationPrepared:
    game_user_id: str
    reserve_key: str
    formation_id: str
    name: str
    grade_id: str
    grade_name: str
    materials: tuple[tuple[str, str], ...]
    treasure_id: str
    modifiers: tuple[tuple[str, str], ...]
    version: int
    treasure_name: str = ""


@dataclass(frozen=True)
class FormationArmResult:
    prepared: FormationPrepared
    replayed: bool


@dataclass(frozen=True)
class FormationNodeRules:
    enemy_formation_first: bool
    target_count_field: str
    target_sort: tuple[str, ...]
    impact_distribution: str
    unique_targets: bool
    minimum_targets: int


@dataclass(frozen=True)
class FormationBattleProfile:
    formation_id: str
    name: str
    grade_name: str
    position: int
    capacity: float
    impact: float
    nodes: int
    transmission: float
    abilities: tuple[Mapping[str, object], ...] = ()
    rotation: Mapping[str, object] | None = None


@dataclass(frozen=True)
class FormationSnapshot:
    prepared: FormationPrepared
    profile: FormationBattleProfile


@dataclass(frozen=True)
class FormationActivationPlan:
    prepared: FormationPrepared
    profile: FormationBattleProfile
    operation: StateMutation


__all__ = [
    "FormationActivationPlan",
    "FormationArmResult",
    "FormationAssessment",
    "FormationBattleProfile",
    "FormationConflictError",
    "FormationChoiceError",
    "FormationDefinition",
    "FormationEntry",
    "FormationError",
    "FormationMaterial",
    "FormationMaterialError",
    "FormationNodeRules",
    "FormationOverview",
    "FormationPrepared",
    "FormationPreview",
    "FormationRequirement",
    "FormationResult",
    "FormationSnapshot",
    "FormationStatus",
    "FormationUnavailableError",
]
