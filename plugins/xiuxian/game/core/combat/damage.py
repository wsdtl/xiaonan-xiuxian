"""晓楠修仙战斗核心使用的固定层级伤害流水线。"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from plugins.xiuxian.game.core.data import round_resource

from .attribute_pipeline import total_damage_bonus
from .models import Fighter, attribute_ratio, clamp


@dataclass(frozen=True)
class DamageRequest:
    amount: float
    label: str
    damage_form: str = "直接"
    defense_rule: str = "普通"
    resource: str = "血气"
    tags: tuple[str, ...] = ()
    can_miss: bool = False
    can_critical: bool = True
    can_block: bool = True
    bypass_shield: bool = False
    #: 本次攻击的威力加成属性名（如「普通攻击威力」「技能威力」），进增伤区相加；空表示无。
    power_attribute: str = ""
    #: 不进增伤区：`伤害加成` 与威力加成都不参与。追加攻击这类「按面板算」的伤害用。
    #: 只跳这一区——防御、五行、减伤照常，那三段是对手与世界的事，不是攻击方的加成。
    skip_bonus: bool = False
    #: 五行等规则层的伤害倍率；在增伤区之后、减伤区之前独立乘一次。
    element_multiplier: float = 1.0


@dataclass(frozen=True)
class DamageFormPolicy:
    """伤害形式的集中语义：输出倍率、最低伤害、吸血、反伤。

    新增伤害形式只改这张表，不再在公式、落地、反应三处分别写字符串判断。
    """

    output_multiplier: bool = True
    minimum_damage: bool = True
    lifesteal: bool = False
    reflect: bool = False


FORM_POLICIES: dict[str, DamageFormPolicy] = {
    "直接": DamageFormPolicy(lifesteal=True, reflect=True),
    "双资源": DamageFormPolicy(
        output_multiplier=False, minimum_damage=False, lifesteal=False, reflect=False
    ),
    "溢出": DamageFormPolicy(
        output_multiplier=False, minimum_damage=False, lifesteal=False, reflect=False
    ),
    "转移": DamageFormPolicy(
        output_multiplier=False, minimum_damage=False, lifesteal=False, reflect=False
    ),
    "反伤": DamageFormPolicy(lifesteal=False, reflect=False),
}
_DEFAULT_FORM_POLICY = DamageFormPolicy(lifesteal=False, reflect=False)


def damage_form_policy(damage_form: str) -> DamageFormPolicy:
    """取伤害形式策略；未知形式保持输出/最低伤害，但不吸血/反伤。"""

    return FORM_POLICIES.get(str(damage_form), _DEFAULT_FORM_POLICY)


@dataclass(frozen=True)
class DamageBreakdown:
    raw: float
    hit_chance: float
    hit_roll: float | None
    critical_chance: float
    critical_roll: float | None
    critical_multiplier: float
    after_critical: float
    defense: float
    effective_defense: float
    defense_multiplier: float
    after_defense: float
    bonus: float
    after_bonus: float
    after_element: float
    reduction: float
    after_reduction: float
    block_chance: float
    block_roll: float | None
    limited: float


@dataclass(frozen=True)
class DamageResolution:
    request: DamageRequest
    hit: bool
    critical: bool
    blocked: bool
    defeated: bool
    shield_broken: bool
    shield_damage: float
    health_damage: float
    overkill: float
    health_before: float
    health_after: float
    soul_damage: float
    soul_before: float
    soul_after: float
    shield_before: float
    shield_after: float
    breakdown: DamageBreakdown
    target_combatant_id: str = ""

    @property
    def actual_damage(self) -> float:
        return round_resource(self.shield_damage + self.health_damage + self.soul_damage)

    def values(self) -> dict[str, Any]:
        value = self.breakdown
        return {
            "原始伤害": value.raw,
            "命中率": value.hit_chance,
            "命中判定值": value.hit_roll,
            "命中": self.hit,
            "暴击率": value.critical_chance,
            "暴击判定值": value.critical_roll,
            "暴击": self.critical,
            "暴击倍率": value.critical_multiplier,
            "暴击后伤害": value.after_critical,
            "原始防御": value.defense,
            "有效防御": value.effective_defense,
            "防御倍率": value.defense_multiplier,
            "防御后伤害": value.after_defense,
            "增伤": value.bonus,
            "增伤后伤害": value.after_bonus,
            "五行后伤害": value.after_element,
            "减伤": value.reduction,
            "减伤后伤害": value.after_reduction,
            "格挡率": value.block_chance,
            "格挡判定值": value.block_roll,
            "格挡": self.blocked,
            "边界后伤害": value.limited,
            "护盾伤害": self.shield_damage,
            "血气伤害": self.health_damage,
            "神魂伤害": self.soul_damage,
            "过量伤害": self.overkill,
            "实际伤害": self.actual_damage,
            "伤害前护盾": self.shield_before,
            "伤害后护盾": self.shield_after,
            "伤害前血气": self.health_before,
            "伤害后血气": self.health_after,
            "伤害前神魂": self.soul_before,
            "伤害后神魂": self.soul_after,
            "资源": self.request.resource,
            "伤害形式": self.request.damage_form,
            "防御规则": self.request.defense_rule,
        }


@dataclass(frozen=True)
class _LandedDamage:
    """边界与落地阶段的结果：最低伤害、护盾与血气各扣多少。"""

    limited: float
    shield_before: float
    shield_after: float
    shield_damage: float
    health_before: float
    health_after: float
    health_damage: float
    soul_before: float
    soul_after: float
    soul_damage: float
    overkill: float


def _missed_resolution(
    request: DamageRequest,
    raw: float,
    hit_chance: float,
    hit_roll: float | None,
    target: Fighter,
) -> DamageResolution:
    """没命中：护盾与血气一点不动，其余各段记为未生效。

    这里的两处构造是**定值**，不是算出来的——它们定义「未命中」在战报里的样子
    （暴击倍率 1.0、防御倍率 1.0…），逐位照抄，改动前先想清楚。
    """

    empty = DamageBreakdown(
        raw=raw,
        hit_chance=hit_chance,
        hit_roll=hit_roll,
        critical_chance=0.0,
        critical_roll=None,
        critical_multiplier=1.0,
        after_critical=raw,
        defense=0.0,
        effective_defense=0.0,
        defense_multiplier=1.0,
        after_defense=raw,
        bonus=0.0,
        after_bonus=raw,
        after_element=raw,
        reduction=0.0,
        after_reduction=raw,
        block_chance=0.0,
        block_roll=None,
        limited=0.0,
    )
    return DamageResolution(
        request,
        False,
        False,
        False,
        False,
        False,
        0.0,
        0.0,
        0.0,
        target.health,
        target.health,
        0.0,
        target.soul,
        target.soul,
        target.shield,
        target.shield,
        empty,
    )


def _blocked_resolution(
    request: DamageRequest,
    raw: float,
    hit_chance: float,
    hit_roll: float | None,
    block_chance: float,
    block_roll: float | None,
    target: Fighter,
) -> DamageResolution:
    """格挡成功：伤害完全免疫（归 0），跳过暴击/防御/增减伤/落地。

    格挡只免伤害，不影响攻击附带的其他效果（控制、负面状态等），那些效果由
    「添加状态」等独立执行器结算，不经过本伤害流水线。
    """

    empty = DamageBreakdown(
        raw=raw,
        hit_chance=hit_chance,
        hit_roll=hit_roll,
        critical_chance=0.0,
        critical_roll=None,
        critical_multiplier=1.0,
        after_critical=0.0,
        defense=0.0,
        effective_defense=0.0,
        defense_multiplier=1.0,
        after_defense=0.0,
        bonus=0.0,
        after_bonus=0.0,
        after_element=0.0,
        reduction=0.0,
        after_reduction=0.0,
        block_chance=block_chance,
        block_roll=block_roll,
        limited=0.0,
    )
    return DamageResolution(
        request,
        True,
        False,
        True,
        False,
        False,
        0.0,
        0.0,
        0.0,
        target.health,
        target.health,
        0.0,
        target.soul,
        target.soul,
        target.shield,
        target.shield,
        empty,
    )


class DamageEngine:
    """只结算一段伤害，不处理技能选择、触发链和奖励。"""

    def __init__(
        self,
        rules: Mapping[str, Any],
        attributes: Mapping[str, Mapping[str, Any]],
    ) -> None:
        self.rules = dict(rules)
        #: 属性定义：读效果时的**基准**来源（见 `models.attribute_ratio`）。
        self.attributes = dict(attributes)

    def resolve(
        self,
        request: DamageRequest,
        *,
        source: Fighter,
        target: Fighter,
        rng: random.Random,
        judge: Callable[[str, float, float | None], bool] | None = None,
    ) -> DamageResolution:
        """按固定顺序走一遍伤害流水线。

        输出倍率 → 命中 → 格挡 → 暴击 → 防御 → 增伤 → 五行 → 减伤 → 边界与落地，
        每段各自成函数（`_*_stage`），判定值（命中 / 格挡 / 暴击）统一走 `judge`；
        没有传 `judge` 时按 `rng.random() < 概率` 自己判。格挡成功则伤害归 0，短路
        后续伤害段（只免伤害，不影响攻击附带的控制/负面效果）。增伤区所有增伤属性
        相加、封底 -100%；减伤区只有伤害减免、封顶 80%。
        """

        if source.ignore_shield and not request.bypass_shield:
            request = replace(request, bypass_shield=True)
        raw = self._raw_damage(request, source, target)
        hit_chance, hit_roll, hit = self._hit_stage(request, source, target, rng, judge)
        if not hit:
            return _missed_resolution(request, raw, hit_chance, hit_roll, target)

        block_chance, block_roll, blocked = self._block_stage(
            request, source, target, rng, judge
        )
        if blocked:
            return _blocked_resolution(
                request, raw, hit_chance, hit_roll, block_chance, block_roll, target
            )

        (
            critical_chance,
            critical_roll,
            critical,
            critical_multiplier,
            after_critical,
        ) = self._critical_stage(request, source, target, raw, rng, judge)
        defense, effective_defense, defense_multiplier, after_defense = (
            self._defense_stage(request, source, target, after_critical)
        )
        bonus, after_bonus = self._bonus_stage(request, source, after_defense)
        after_element = after_bonus * max(0.0, float(request.element_multiplier))
        reduction, after_reduction = self._reduction_stage(
            request, target, after_element
        )
        landed = self._land_stage(request, target, after_reduction)

        breakdown = DamageBreakdown(
            raw=raw,
            hit_chance=hit_chance,
            hit_roll=hit_roll,
            critical_chance=critical_chance,
            critical_roll=critical_roll,
            critical_multiplier=critical_multiplier,
            after_critical=after_critical,
            defense=defense,
            effective_defense=effective_defense,
            defense_multiplier=defense_multiplier,
            after_defense=after_defense,
            bonus=bonus,
            after_bonus=after_bonus,
            after_element=after_element,
            reduction=reduction,
            after_reduction=after_reduction,
            block_chance=block_chance,
            block_roll=block_roll,
            limited=landed.limited,
        )
        return DamageResolution(
            request,
            True,
            critical,
            blocked,
            (landed.health_before > 0 and landed.health_after <= 0)
            or (landed.soul_before > 0 and landed.soul_after <= 0),
            landed.shield_before > 0 and landed.shield_after <= 0,
            landed.shield_damage,
            landed.health_damage,
            landed.overkill,
            landed.health_before,
            landed.health_after,
            landed.soul_damage,
            landed.soul_before,
            landed.soul_after,
            landed.shield_before,
            landed.shield_after,
            breakdown,
        )

    def settle(self, resolution: DamageResolution, target: Fighter) -> None:
        """把已解析的护盾/血气/神魂结果写回目标；不重掷判定。

        伤害公式与资源写回的唯一入口。事件层可以在调用前改写 resolution，
        但不能绕过这里直接改目标资源。
        """

        target.shield = resolution.shield_after
        if resolution.request.resource == "神魂":
            target.soul = resolution.soul_after
        else:
            target.health = resolution.health_after

    def _raw_damage(
        self, request: DamageRequest, source: Fighter, target: Fighter
    ) -> float:
        """基数与全局输出倍率。

        输出倍率是和 `恢复倍率` 对称的总闸。整条流水线都从 raw 长出来，所以乘在这里
        等于同比例缩放所有伤害，卡的相对强弱不变。**只放大「打向别人」的伤害**：
        自伤（血祭代价一类）是成本不是输出，跟着一起放大等于把成本也乘几倍，会让
        代价型卡整体失真。
        """

        raw = max(0.0, float(request.amount))
        if not damage_form_policy(request.damage_form).output_multiplier:
            return raw
        if source.side != target.side:
            raw *= max(0.0, float(self.rules.get("输出倍率", 100))) / 100.0
            for rule in source.fixed_damage_rules:
                raw = rule.apply(source, target, raw)
        return raw

    def _hit_stage(
        self,
        request: DamageRequest,
        source: Fighter,
        target: Fighter,
        rng: random.Random,
        judge: Callable[[str, float, float | None], bool] | None,
    ) -> tuple[float, float | None, bool]:
        """命中：命中率夹在上下限之间，判定值只在 `can_miss` 时才掷。"""

        minimum_hit = float(self.rules.get("最低命中率", 20)) / 100.0
        maximum_hit = float(self.rules.get("最高命中率", 100)) / 100.0
        base_hit = float(self.rules.get("基础命中率", 95)) / 100.0
        # 命中与闪避走概率窗口，不相减：命中100 打 闪避80 是 60%，不是 20%。
        # 相减会让高闪避把命中属性整个抹平，低命中的人永远停在最低命中率上。
        hit_rate = self._percent(source, "命中率", base_hit)
        dodge_rate = self._percent(target, "闪避率")
        hit_chance = clamp(
            (hit_rate - dodge_rate + 1.0) / 2.0,
            minimum_hit,
            maximum_hit,
        )
        hit_roll = rng.random() if request.can_miss else None
        hit = not request.can_miss or (
            judge("命中", hit_chance, hit_roll)
            if judge is not None
            else bool(hit_roll is not None and hit_roll < hit_chance)
        )
        return hit_chance, hit_roll, hit

    def _critical_stage(
        self,
        request: DamageRequest,
        source: Fighter,
        target: Fighter,
        raw: float,
        rng: random.Random,
        judge: Callable[[str, float, float | None], bool] | None,
    ) -> tuple[float, float | None, bool, float, float]:
        """暴击：倍率有下限 1.0 与全局上限，未暴击时倍率为 1.0。"""

        critical_chance = clamp(
            self._percent(source, "暴击率") - self._percent(target, "抗暴率"),
            0.0,
            1.0,
        )
        critical_roll = rng.random() if request.can_critical else None
        critical = bool(
            request.can_critical
            and (
                judge("暴击", critical_chance, critical_roll)
                if judge is not None
                else critical_roll is not None and critical_roll < critical_chance
            )
        )
        critical_multiplier = 1.0
        if critical:
            critical_multiplier = max(
                1.0,
                self._percent(source, "暴击伤害")
                - self._percent(target, "暴击伤害减免"),
            )
            critical_multiplier = min(
                critical_multiplier,
                float(self.rules.get("最高暴击倍率", 400)) / 100.0,
            )
        after_critical = raw * critical_multiplier
        return (
            critical_chance,
            critical_roll,
            critical,
            critical_multiplier,
            after_critical,
        )

    def _defense_stage(
        self,
        request: DamageRequest,
        source: Fighter,
        target: Fighter,
        after_critical: float,
    ) -> tuple[float, float, float, float]:
        """防御：先按比例穿透削防御，再走防御常数曲线。

        `无视防御` 与 `真实` 都不看防御；有效防御为负时曲线翻到另一支（等于加伤）。
        """

        defense = 0.0
        effective_defense = 0.0
        defense_multiplier = 1.0
        if request.defense_rule not in {"无视防御", "真实"}:
            defense = target.value("防御", 0.0)
            rate_penetration = clamp(self._percent(source, "比例穿透"), 0.0, 1.0)
            effective_defense = defense * (1.0 - rate_penetration) if defense > 0 else defense
            constant = max(0.0001, float(self.rules.get("防御常数", 100)))
            if effective_defense >= 0:
                defense_multiplier = constant / (constant + effective_defense)
            else:
                defense_multiplier = 2.0 - constant / (constant - effective_defense)
        after_defense = after_critical * defense_multiplier
        return defense, effective_defense, defense_multiplier, after_defense

    def _bonus_stage(
        self,
        request: DamageRequest,
        source: Fighter,
        after_defense: float,
    ) -> tuple[float, float]:
        """增伤区：所有增伤属性直接相加，可负，封底 -100%。

        总增伤 = 伤害加成 + 本次攻击的威力加成（普攻威力/技能威力，相对 100 的偏移）。
        封底 -100%：负增幅即减伤，最低把伤害压到 0，不会出现负伤害。
        `真实` 规则跳过这一段。
        """

        if request.defense_rule == "真实":
            return 1.0, after_defense
        if request.skip_bonus:
            # 面板伤害：增伤区整段跳过，面板算出多少就是多少。
            return 0.0, after_defense
        percentages: dict[str, float] = {
            "伤害加成": (self._percent(source, "伤害加成") - 1.0) * 100.0
        }
        if request.power_attribute:
            percentages["威力加成"] = (
                self._percent(source, request.power_attribute) - 1.0
            ) * 100.0
        bonus = total_damage_bonus(percentages)
        bonus = max(-1.0, bonus)
        after_bonus = after_defense * (1.0 + bonus)
        return bonus, after_bonus

    def _reduction_stage(
        self,
        request: DamageRequest,
        target: Fighter,
        after_element: float,
    ) -> tuple[float, float]:
        """减伤区：只有「伤害减免」，封顶 80%，负减免作易伤。

        `真实` 规则跳过这一段。
        """

        if request.defense_rule == "真实":
            return 1.0, after_element
        reduction = min(
            self._percent(target, "伤害减免"),
            self._attribute_max_ratio("伤害减免"),
        )
        after_reduction = after_element * (1.0 - reduction)
        return reduction, after_reduction

    def _block_stage(
        self,
        request: DamageRequest,
        source: Fighter,
        target: Fighter,
        rng: random.Random,
        judge: Callable[[str, float, float | None], bool] | None,
    ) -> tuple[float, float | None, bool]:
        """格挡：格挡成功则完全免疫该次伤害（在命中后、暴击前判定）。

        格挡率是单一属性，不再减破格率；格挡成功即伤害归 0，无「格挡减伤」比例。
        `真实` 规则不掷判定值。
        """

        # 被控住就抬不起手：身上挂着控制状态时格挡率视为 0。
        controlled = any(
            status.is_control and status.stacks > 0 for status in target.statuses
        )
        block_chance = (
            0.0
            if controlled
            else clamp(
                self._percent(target, "格挡率"),
                0.0,
                self._attribute_max_ratio("格挡率"),
            )
        )
        block_roll = (
            rng.random()
            if request.can_block and request.defense_rule != "真实"
            else None
        )
        blocked = bool(
            request.can_block
            and request.defense_rule != "真实"
            and (
                judge("格挡", block_chance, block_roll)
                if judge is not None
                else block_roll is not None and block_roll < block_chance
            )
        )
        return block_chance, block_roll, blocked

    def _land_stage(
        self, request: DamageRequest, target: Fighter, after_reduction: float
    ) -> _LandedDamage:
        """边界与落地：先托底到最低伤害，再依次扣护盾、扣血气、记过量。

        护盾与血气的扣减顺序决定「护盾伤害 + 血气伤害 = 实际伤害」，不要调换。
        """

        limited = max(0.0, after_reduction)
        if limited > 0 and damage_form_policy(request.damage_form).minimum_damage:
            limited = max(float(self.rules.get("最低伤害", 1)), limited)
        limited = round_resource(limited)
        shield_before = target.shield
        shield_damage = 0.0 if request.bypass_shield else min(shield_before, limited)
        shield_after = round_resource(max(0.0, shield_before - shield_damage))
        pending = round_resource(max(0.0, limited - shield_damage))
        health_before = target.health
        soul_before = target.soul
        if request.resource == "神魂":
            health_after = health_before
            health_damage = 0.0
            soul_damage = min(max(0.0, soul_before), pending)
            soul_after = round_resource(max(0.0, soul_before - soul_damage))
        else:
            health_damage = min(max(0.0, health_before), pending)
            health_after = round_resource(max(0.0, health_before - health_damage))
            soul_after = soul_before
            soul_damage = 0.0
        overkill = round_resource(max(0.0, pending - (health_damage + soul_damage)))
        return _LandedDamage(
            limited,
            shield_before,
            shield_after,
            shield_damage,
            health_before,
            health_after,
            health_damage,
            soul_before,
            soul_after,
            soul_damage,
            overkill,
        )

    @staticmethod
    def with_minimum_resource(
        resolution: DamageResolution,
        minimum_resource: float,
    ) -> DamageResolution:
        minimum = max(0.01, round_resource(minimum_resource)) if minimum_resource > 0 else 0.0
        if resolution.request.resource == "神魂":
            floor = max(0.0, min(resolution.soul_before, minimum))
            pending = round_resource(max(0.0, resolution.breakdown.limited - resolution.shield_damage))
            soul_damage = min(round_resource(max(0.0, resolution.soul_before - floor)), pending)
            soul_after = round_resource(max(floor, resolution.soul_before - soul_damage))
            overkill = round_resource(max(0.0, pending - soul_damage))
            return replace(
                resolution,
                defeated=False,
                soul_damage=soul_damage,
                soul_after=soul_after,
                overkill=overkill,
            )
        floor = max(0.0, min(resolution.health_before, minimum))
        pending = round_resource(max(0.0, resolution.breakdown.limited - resolution.shield_damage))
        health_damage = min(round_resource(max(0.0, resolution.health_before - floor)), pending)
        health_after = round_resource(max(floor, resolution.health_before - health_damage))
        overkill = round_resource(max(0.0, pending - health_damage))
        return replace(
            resolution,
            defeated=False,
            health_damage=health_damage,
            health_after=health_after,
            overkill=overkill,
        )

    @staticmethod
    def with_limited_damage(
        resolution: DamageResolution,
        amount: float,
        target: Fighter | None = None,
    ) -> DamageResolution:
        """最终伤害包只重建落地；读取当前资源，不重掷命中、暴击与格挡。"""

        if target is not None:
            resolution = replace(
                resolution, health_before=target.health, health_after=target.health,
                soul_before=target.soul, soul_after=target.soul,
                shield_before=target.shield, shield_after=target.shield,
            )
        limited = max(0.0, float(amount))
        shield_damage = (
            0.0
            if resolution.request.bypass_shield
            else min(resolution.shield_before, limited)
        )
        shield_after = max(0.0, resolution.shield_before - shield_damage)
        pending = max(0.0, limited - shield_damage)
        if resolution.request.resource == "神魂":
            soul_damage = min(max(0.0, resolution.soul_before), pending)
            soul_after = max(0.0, resolution.soul_before - soul_damage)
            overkill = max(0.0, pending - soul_damage)
            return replace(
                resolution,
                defeated=resolution.soul_before > 0 and soul_after <= 0,
                shield_broken=resolution.shield_before > 0 and shield_after <= 0,
                shield_damage=shield_damage,
                soul_damage=soul_damage,
                overkill=overkill,
                soul_after=soul_after,
                shield_after=shield_after,
                breakdown=replace(resolution.breakdown, limited=limited),
            )
        health_damage = min(max(0.0, resolution.health_before), pending)
        health_after = max(0.0, resolution.health_before - health_damage)
        overkill = max(0.0, pending - health_damage)
        return replace(
            resolution,
            defeated=resolution.health_before > 0 and health_after <= 0,
            shield_broken=resolution.shield_before > 0 and shield_after <= 0,
            shield_damage=shield_damage,
            health_damage=health_damage,
            overkill=overkill,
            health_after=health_after,
            shield_after=shield_after,
            breakdown=replace(resolution.breakdown, limited=limited),
        )

    def _attribute_max_ratio(self, name: str) -> float:
        return float(self.attributes[name]["最高值"]) / 100.0

    def _percent(
        self, target: Fighter, attribute: str, default: float | None = None
    ) -> float:
        """读一个效果的比值；基准与口径见 `models.attribute_ratio`。"""

        return attribute_ratio(target, attribute, self.attributes, default)
