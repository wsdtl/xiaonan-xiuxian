"""战斗核心微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .elements import default_five_elements
from .loadout import CombatLoadout


@dataclass(frozen=True)
class CombatStatus:
    initialized: bool
    build_count: int
    ability_count: int
    event_count: int
    environment_count: int
    formation_count: int = 0


@dataclass(frozen=True)
class CombatFieldSpec:
    """由战场服务准备、由战斗核心执行的环境引用。"""

    environment_id: str
    scene: str
    origin: str
    xy: tuple[int, int] | None = None
    altitude: int | None = None
    terrain: str = ""


@dataclass(frozen=True)
class CombatFormationSpec:
    """战场级阵法引用；阵法不占角色修行槽位。"""

    formation_id: str
    grade: str = "黄品"
    position: int = 0
    materials: Mapping[str, float] = field(default_factory=dict)
    #: 阵法主人所在的战斗编组；空串表示无主。
    owner_group: str = ""
    #: 内部/判据可钉死策略；正式战斗留空，由战斗随机选择。
    target_policy: str = ""


@dataclass(frozen=True)
class CombatMedicineSpec:
    """调用方提交的战斗恢复丹快照，不依赖物品业务对象。"""

    stack_key: str
    medicine_id: str
    grade_id: str
    recovery_percentages: Mapping[str, float]
    grade_order: int = 0


@dataclass(frozen=True)
class CombatBuildRef:
    section: str
    content_id: str
    instance_id: str = ""
    born_order: int = 0
    power_multiplier: float = 1.0


@dataclass(frozen=True)
class CombatGroupSpec:
    """一次战斗中的编组边界；成员身份仍由 CombatantSpec 提供。"""

    combat_group_id: str
    member_ids: tuple[str, ...]
    primary_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        members = tuple(str(value).strip() for value in self.member_ids)
        primaries = tuple(str(value).strip() for value in self.primary_ids)
        if (
            not str(self.combat_group_id).strip()
            or not members
            or any(not value for value in members)
        ):
            raise ValueError("编组必须有非空编号和成员")
        if len(set(members)) != len(members):
            raise ValueError("编组成员编号不能重复")
        if not primaries or any(value not in members for value in primaries):
            raise ValueError("编组主战者必须属于本编组")


@dataclass(frozen=True)
class CombatMomentumSpec:
    """武器的战斗内兵势载体；监听只读，计量由本场上下文持有。"""

    name: str
    source: str
    source_name: str
    initial_tier: int
    max_tier: int
    listeners: tuple[Mapping[str, Any], ...] = ()


@dataclass(frozen=True)
class CombatStatusSpec:
    """由其他核心服务准备、由战斗核心解析监听节点的战前状态。"""

    name: str
    category: str
    remaining_actions: int
    duration_unit: str
    modifiers: tuple[tuple[str, float], ...] = ()
    listeners: tuple[Mapping[str, Any], ...] = ()
    source: str = ""
    source_name: str = ""
    metadata: tuple[tuple[str, str | int | float], ...] = ()
    stacks: int = 1
    maximum_stacks: int = 1
    action_limits: tuple[str, ...] = ()
    build_instance: str = ""


@dataclass(frozen=True)
class CombatInjurySpec:
    """由伤势核心准备、由战斗核心解释的长期伤势快照。"""

    name: str
    category: str
    remaining_actions: int
    duration_unit: str
    modifiers: tuple[tuple[str, float], ...] = ()
    action_limits: tuple[str, ...] = ()
    source: str = ""
    source_name: str = ""
    metadata: tuple[tuple[str, str | int | float], ...] = ()
    stacks: int = 1
    maximum_stacks: int = 1


@dataclass(frozen=True)
class CombatantSpec:
    id: str
    name: str
    attributes: Mapping[str, float]
    level: int = 1
    combatant_type: str = "修士"
    attack_ratio: float = 1.0
    soul_ratio: float = 0.0
    build: tuple[CombatBuildRef, ...] = ()
    loadout: CombatLoadout | None = None
    health: float | None = None
    spirit: float | None = None
    soul: float | None = None
    shield: float = 0.0
    statuses: tuple[Mapping[str, Any], ...] = ()
    prepared_statuses: tuple[CombatStatusSpec, ...] = ()
    momentum: CombatMomentumSpec | None = None
    prepared_injuries: tuple[CombatInjurySpec, ...] = ()
    cooldowns: Mapping[str, int] = field(default_factory=dict)
    inventory: Mapping[str, int] = field(default_factory=dict)
    inventory_owner_id: str = ""
    auto_medicine: bool = False
    medicine_threshold: float = 0.3
    medicine_multiplier: float = 1.0
    skill_cursor: int = 0
    owner_id: str = ""
    controller_id: str = ""
    combat_group_id: str = ""
    group_role: str = "主战者"
    form: str = "本相"
    forms: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    tags: tuple[str, ...] = ()
    tactic: tuple[Mapping[str, Any], ...] = ()
    battle_profile: Mapping[str, Any] = field(default_factory=dict)
    gender: str = ""
    five_elements: Mapping[str, float] = field(
        default_factory=default_five_elements
    )
    #: 所属种族的天生属性加成（数值口径，直接加到属性上）。
    race_bonus: Mapping[str, float] = field(default_factory=dict)
    #: **计不计胜负**：讨伐的属从不算（斩首即胜，也把「打赢了还在磨」的时间砍掉）。默认计。
    counts_for_victory: bool = True
    #: 血脉的 DNA（12 位）：从角色存档带进战斗，供「行动开始按气血重算血脉」用。
    dna: str = ""

    #: 血脉是否失效（寿元将尽）：为真则这一场不算血脉那一份。
    bloodline_disabled: bool = False
    #: **等级成长那一份**（属性 → 增量）：从 1 级到当前级累计的等级成长。它要被「放大成长的百分比」乘。
    growth_base: Mapping[str, float] = field(default_factory=dict)
    #: 等级成长上的基础属性百分比（分数，0.1 = 10%）。
    growth_percentages: Mapping[str, float] = field(default_factory=dict)
    #: **放大成长的百分比之和**（觉醒倍数 + 兵势百分比）。等级成长那一份乘它；1.0 表示不放大。
    growth_amplifier: float = 1.0

    content_id: str = ""


@dataclass(frozen=True)
class CombatantReportSpec:
    id: str
    title: str = ""
    color: str = ""
    moves: tuple[str, ...] = ()
    abilities: tuple[str, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CombatReportSpec:
    participants: tuple[CombatantReportSpec, ...] = ()
    scene: str = "青岚山演武台"
    generated_at: str | None = None


@dataclass(frozen=True)
class CombatRequest:
    left_team: tuple[CombatantSpec, ...]
    right_team: tuple[CombatantSpec, ...]
    seed: int
    action_limit: int
    medicine_definitions: tuple[CombatMedicineSpec, ...] = ()
    medicine_selection_strategy: str = ""
    report: CombatReportSpec | None = None
    field: CombatFieldSpec | None = None
    left_formations: tuple[CombatFormationSpec, ...] = ()
    right_formations: tuple[CombatFormationSpec, ...] = ()
    left_groups: tuple[CombatGroupSpec, ...] = ()
    right_groups: tuple[CombatGroupSpec, ...] = ()
    #: 业务结算需要的事件类型；即使战报展示隐藏，也须保留在结果轨迹中。
    required_event_kinds: tuple[str, ...] = ()


@dataclass(frozen=True)
class CombatFieldResult:
    environment_id: str
    name: str
    scene: str
    origin: str
    xy: tuple[int, int] | None
    altitude: int | None
    terrain: str
    stage_index: int
    stage_name: str
    accumulated_damage: float
    health_basis: float

    @property
    def damage_ratio(self) -> float:
        if self.health_basis <= 0:
            return 0.0
        return self.accumulated_damage / self.health_basis


@dataclass(frozen=True)
class CombatFormationResult:
    formation_id: str
    name: str
    grade: str
    side: int
    position: int
    capacity: float
    remaining_capacity: float
    impact: float
    nodes: int
    rotations: int
    collapsed: bool
    owner_group: str = ""
    #: 战场内唯一的阵法实例编号；模板编号仍是 formation_id。
    instance_id: str = ""


@dataclass(frozen=True)
class StatusResult:
    name: str
    category: str
    remaining_turns: int
    source: str
    source_name: str
    source_ability: str
    build_instance: str
    modifiers: Mapping[str, float]
    stacks: int
    max_stacks: int
    duration_unit: str
    action_limits: tuple[str, ...]
    listeners: tuple[Mapping[str, Any], ...]
    values: Mapping[str, Any]
    expire_with_source: bool
    percentage_modifiers: Mapping[str, float] = field(default_factory=dict)
    is_control: bool = False
    control_base_hit: float = 100.0
    control_type: str = ""
    repeat_mode: str = "刷新持续"
    stack_scope: str = "同名共享"
    allow_cross_build: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "名称": self.name,
            "类别": self.category,
            "剩余行动": self.remaining_turns,
            "来源": self.source,
            "来源名称": self.source_name,
            "来源能力": self.source_ability,
            "构筑实例": self.build_instance,
            "属性": dict(self.modifiers),
            "层数": self.stacks,
            "层数上限": self.max_stacks,
            "持续单位": self.duration_unit,
            "行动限制": list(self.action_limits),
            "监听": [dict(value) for value in self.listeners],
            "记录": dict(self.values),
            "来源退场时移除": self.expire_with_source,
            "效果": dict(self.percentage_modifiers),
            "是否控制": self.is_control,
            "控制基础命中率": self.control_base_hit,
            "控制类型": self.control_type,
            "重复方式": self.repeat_mode,
            "叠加范围": self.stack_scope,
            "允许跨构筑": self.allow_cross_build,
        }


@dataclass(frozen=True, slots=True)
class BattleEvent:
    turn: int
    kind: str
    source: str
    target: str
    text: str
    amount: float = 0.0
    values: Mapping[str, Any] = field(default_factory=dict)
    tags: tuple[str, ...] = ()
    ability: str = ""
    source_id: str = ""
    target_combatant_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "turn": self.turn,
            "kind": self.kind,
            "source": self.source,
            "target": self.target,
            "text": self.text,
            "amount": self.amount,
            "values": dict(self.values),
            "tags": list(self.tags),
            "ability": self.ability,
            "source_id": self.source_id,
            "target_combatant_id": self.target_combatant_id,
        }


@dataclass(frozen=True)
class CombatantResult:
    id: str
    name: str
    attributes: Mapping[str, float]
    level: int
    combatant_type: str
    health: float
    spirit: float
    soul: float
    shield: float
    statuses: tuple[StatusResult, ...]
    cooldowns: Mapping[str, int]
    inventory: Mapping[str, int]
    consumed_items: Mapping[str, int]
    inventory_owner_id: str
    skill_cursor: int
    form: str = "本相"
    owner_id: str = ""
    controller_id: str = ""
    combat_group_id: str = ""
    group_role: str = "主战者"
    counts_for_victory: bool = True
    five_elements: Mapping[str, float] = field(default_factory=dict)
    soul_max: float = 0.0
    shield_max: float = 0.0
    initial_resources: Mapping[str, float] = field(default_factory=dict)
    initial_max: Mapping[str, float] = field(default_factory=dict)
    health_max: float = 0.0
    spirit_max: float = 0.0
    effective_speed: float | None = None

    @property
    def alive(self) -> bool:
        #: 血气与神魂是两条同构命线，任一归零即死。
        return self.health > 0 and self.soul > 0


@dataclass(frozen=True)
class CombatResult:
    left: CombatantResult
    right: CombatantResult
    actions: int
    events: tuple[BattleEvent, ...]
    trigger_activations: int = 0
    left_team: tuple[CombatantResult, ...] = ()
    right_team: tuple[CombatantResult, ...] = ()
    report: Mapping[str, Any] | None = None
    field: CombatFieldResult | None = None
    formations: tuple[CombatFormationResult, ...] = ()
    total_event_count: int = 0
    diagnostics: tuple[Mapping[str, Any], ...] = ()

    @property
    def left_results(self) -> tuple[CombatantResult, ...]:
        if self.left_team or self.right_team:
            return self.left_team
        return (self.left,)

    @property
    def right_results(self) -> tuple[CombatantResult, ...]:
        if self.left_team or self.right_team:
            return self.right_team
        return (self.right,)

    @property
    def winner_side(self) -> str | None:
        left_alive = any(
            result.alive and result.counts_for_victory for result in self.left_results
        )
        right_alive = any(
            result.alive and result.counts_for_victory for result in self.right_results
        )
        if left_alive == right_alive:
            return None
        return "left" if left_alive else "right"

    @property
    def winner_id(self) -> str | None:
        winner_side = self.winner_side
        if winner_side is None:
            return None
        values = self.left_results if winner_side == "left" else self.right_results
        return next(
            (value.id for value in values if value.alive and value.counts_for_victory),
            None,
        )

    @property
    def draw(self) -> bool:
        return self.winner_id is None


__all__ = [
    "BattleEvent",
    "CombatBuildRef",
    "CombatFieldResult",
    "CombatFieldSpec",
    "CombatFormationResult",
    "CombatFormationSpec",
    "CombatInjurySpec",
    "CombatMedicineSpec",
    "CombatReportSpec",
    "CombatRequest",
    "CombatResult",
    "CombatStatus",
    "CombatStatusSpec",
    "CombatantReportSpec",
    "CombatantResult",
    "CombatantSpec",
    "StatusResult",
]
