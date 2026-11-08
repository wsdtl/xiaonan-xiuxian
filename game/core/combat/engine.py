"""行动条与技能 CD 驱动的 JSON 战斗核心。"""

from __future__ import annotations

from game.core.bloodline import BloodlineService

from .models import (
    EventFrame,
    ActionIntent,
    BattleContext,
    CombatCatalog,
    Fighter,
    copy_definition,
    PreparedCombatField,
    PreparedFormation,
    RuntimeCombatantSnapshot,
    RuntimeBingshi,
    RuntimeCombatField,
    RuntimeFormation,
    RuntimeInjury,
    Skill,
    StatusState,
    copy_skills,
)


import copy
import math
import random
import re
import sys
from collections.abc import Callable, Mapping
from typing import Any

from .contracts import (
    BattleEvent,
    CombatantResult,
    CombatFieldResult,
    CombatFormationResult,
    CombatResult,
    StatusResult,
)
from .damage import DamageEngine, DamageRequest, DamageResolution
from .derivation import DerivationPipeline, DerivationRule
from .effective import EffectiveLimits
from .fixed_rules import FixedDamageRule, TargetCondition, TargetPriority
from .mechanics import AbilityRuntime
from .response_chain import (
    MAX_CHAIN_LINKS,
    ResponseChain,
    RootChain,
    ResponseEntry,
    ResponseProvider,
    ResponseWindow,
)

#: 递归派发用的进程递归下限：两层链的上限写在数据里，帧数要跟得上（见 `__init__`）。
RECURSION_LIMIT = 8000

#: 阵法在敌方阵基清空后的修士目标策略；正式战斗每座阵法随机取一个。
FORMATION_TARGET_POLICIES = ("残血", "最高攻击", "最高速度", "最低防御", "前排")

def _core_rules(
    attack_ratio: float, soul_ratio: float
) -> tuple[DerivationRule, ...]:
    """核心派生：力量是共同源，攻击和神识各读一次，不互相消费。"""

    return (
        DerivationRule(
            "力量→攻击", "力量", "攻击", float(attack_ratio), 10, replace_target=True
        ),
        DerivationRule(
            "力量→神识", "力量", "神识", float(soul_ratio), 10, replace_target=True
        ),
    )


def _core_derivation(attack_ratio: float, soul_ratio: float) -> DerivationPipeline:
    return DerivationPipeline(_core_rules(attack_ratio, soul_ratio))


class BattleEngine(AbilityRuntime):
    """执行自动战斗；所有内容规则均来自传入的 JSON 目录。"""

    def __init__(
        self,
        combat_rules: Mapping[str, Any] | None = None,
        recorded_facts: frozenset[str] | None = None,
        bloodline: BloodlineService | None = None,
        response_provider: ResponseProvider | None = None,
    ) -> None:
        rules = dict(combat_rules or {})
        #: 战斗日志记哪些事实键（`展示/战报.json` 的 `标准化.记录事实`），见 `_recorded_facts`。
        #: `None` = 不筛（没接线时照旧全记）：这个方向的默认值是安全的——忘了接线只会
        #: 「没省下来」，不会把该记的东西丢掉；漏记由 `战报记录通道` 判据兜。
        self.recorded_facts = (
            None if recorded_facts is None else frozenset(recorded_facts)
        )
        #: 血脉核心：给基础加法与觉醒倍数；None = 没接线（照旧不算血脉）。
        self._bloodline = bloodline
        #: 把原子结果翻译成响应条目；默认由引擎自己读取带响应ID的监听。
        self._response_provider = response_provider or self
        # 事件与能力是**递归派发**的：一层连锁要吃掉好几个 Python 帧。两条链的上限写在
        # 数据里（`规则/行动.json`），所以进程的递归上限必须跟着抬——否则一条合法但很深的
        # 连锁（返照家族的 `资变` ↔ `伤后` 自环，15 组讨伐实测到事件 141 层 / 能力 244 层）
        # 会先撞上 Python 的 1000 帧上限，报 `RecursionError` 而不是走引擎自己的墙。
        if sys.getrecursionlimit() < RECURSION_LIMIT:
            sys.setrecursionlimit(RECURSION_LIMIT)
        self.catalog = CombatCatalog.from_mapping(rules)
        self._attribute_defaults = {
            name: float(definition.get("默认值", 0.0))
            for name, definition in self.catalog.attributes.items()
        }
        self._effective_limits = EffectiveLimits.from_definitions(
            self.catalog.attributes
        )
        self._event_names = frozenset(self.catalog.events)
        self._event_depth_limit = int(
            self.catalog.action_rules.get(
                "事件链深度上限", AbilityRuntime.MAX_EVENT_DEPTH
            )
        )
        self._ability_depth_limit = int(
            self.catalog.action_rules.get(
                "能力链深度上限", AbilityRuntime.MAX_ABILITY_DEPTH
            )
        )
        # 资源定义在战斗期间只读；资源结算是高频路径，避免每次通过目录映射再做
        # 一层动态查找，同时保留未登记资源的原有报错。
        self._resource_definitions = dict(self.catalog.resources)
        # 恢复资源是最密集的原子路径之一。字段名与上限属性均来自冻结的资源定义，
        # 提前摊平后，战斗内每次读取只需一次资源名查表，仍保留未知资源的报错边界。
        self._resource_runtime = {
            name: (
                definition,
                AbilityRuntime._RESOURCE_FIELDS.get(name),
                str(definition.get("上限属性") or ""),
                float(definition.get("最低值", 0.0) or 0.0),
            )
            for name, definition in self._resource_definitions.items()
        }
        five_elements = self.catalog.five_elements
        self._element_generating = {
            str(item["来源"]): str(item["目标"])
            for item in five_elements.get("相生", ())
        }
        self._element_overcoming = {
            str(item["来源"]): str(item["目标"])
            for item in five_elements.get("相克", ())
        }
        # `时序.来源层级` 只由装配期的静态内容决定（启动期已校验：来源非空不重复、序位非负
        # 不重复），而派发监听与排主动技能一场要问它 10 万次（见 `_source_layer`），所以
        # 在装配期一次摊成「来源 → 序位」。`setdefault` 保留**第一条**命中的来源，与原先
        # 「逐条扫描、命中即返回」同口径（校验已保证来源不重复，这里只是把口径写死）。
        source_layers: dict[str, int] = {}
        for entry in self.catalog.timing.get("来源层级") or ():
            source_layers.setdefault(str(entry.get("来源") or ""), int(entry["序位"]))
        self._source_layers = source_layers
        self.damage = DamageEngine(self.catalog.damage_rules, self.catalog.attributes)
        self._ability_handlers: dict[str, Callable[..., bool]] = {
            "顺序执行": self._ability_sequence,
            "条件执行": self._ability_conditional,
            "随机执行": self._ability_random,
            "遍历目标": self._ability_iterate,
            "重复执行": self._ability_repeat,
            "尝试执行": self._ability_attempt,
            "事务执行": self._ability_transaction,
            "监听事件": self._ability_listener,
            "造成伤害": self._ability_damage,
            "恢复资源": self._ability_recover_resource,
            "消耗资源": self._ability_consume_resource,
            "支付代价": self._ability_pay_cost,
            "设置资源": self._ability_set_resource,
            "转移资源": self._ability_transfer_resource,
            "添加状态": self._ability_add_status,
            "移除状态": self._ability_remove_status,
            "修改状态层数": self._ability_modify_status_stacks,
            "修改状态持续": self._ability_modify_status_duration,
            "复制状态": self._ability_copy_status,
            "转移状态": self._ability_transfer_status,
            "修改行动条": self._ability_modify_action_progress,
            "修改技能冷却": self._ability_modify_cooldown,
            "修改构筑计量": self._ability_modify_counter,
            "追加攻击": self._ability_additional_attack,
            "转移伤害": self._ability_transfer_damage,
            "抵挡致命伤害": self._ability_fatal_guard,
            "复活": self._ability_revive,
            "修改事件数值": self._ability_modify_event_value,
            "修改事件目标": self._ability_modify_event_target,
            "修改事件标签": self._ability_modify_event_tags,
            "取消事件": self._ability_cancel_event,
            "触发技能": self._ability_trigger_skill,
            "记录战斗事实": self._ability_record_fact,
            "修改战斗关联": self._ability_modify_relation,
            "修改技能": self._ability_modify_skill,
            "复制技能": self._ability_copy_skill,
            "修改行动意图": self._ability_modify_intent,
            "转化事件": self._ability_transform_event,
            "修改判定": self._ability_modify_judgement,
            "修改战场规则": self._ability_modify_battle_rule,
            "保存结果": self._ability_save_result,
            "切换形态": self._ability_switch_form,
            "修改归属": self._ability_modify_ownership,
            "回放效果": self._ability_replay_effect,
            "修改战术": self._ability_modify_tactic,
        }
        self._condition_handlers = {
            "概率条件": self._condition_probability,
            "数值条件": self._condition_numeric,
            "状态条件": self._condition_status,
            "类型条件": self._condition_type,
            "组合条件": self._condition_combined,
            "标签条件": self._condition_tags,
            "战斗事实条件": self._condition_battle_fact,
        }
        self._value_handlers = {
            "读取数值": self._value_read,
            "计算数值": self._value_calculate,
            "随机数值": self._value_random,
            "聚合数值": self._value_aggregate,
        }
        self._target_handlers = {"选择目标": self._target_select}
        self._skill_selector_handlers = {"选择技能": self._skills_select}
        self._assembly_handlers = {
            "装配属性": self._assemble_attributes,
            "属性溢出转化": self._assemble_overflow,
            "固定增伤": self._assemble_fixed_damage,
            "装配主动技能": self._assemble_active_skill,
            "装配被动技能": self._assemble_passive_skill,
        }

    def simulate(
        self,
        *,
        left: tuple[RuntimeCombatantSnapshot, ...],
        right: tuple[RuntimeCombatantSnapshot, ...],
        medicine_definitions: dict[str, Any],
        medicine_selection_strategy: str,
        seed: int,
        action_limit: int,
    ) -> CombatResult:
        return self.simulate_teams(
            left=(left,),
            right=(right,),
            medicine_definitions=medicine_definitions,
            medicine_selection_strategy=medicine_selection_strategy,
            seed=seed,
            action_limit=action_limit,
        )

    def simulate_teams(
        self,
        *,
        left: tuple[RuntimeCombatantSnapshot, ...],
        right: tuple[RuntimeCombatantSnapshot, ...],
        medicine_definitions: dict[str, Any],
        medicine_selection_strategy: str,
        seed: int,
        action_limit: int,
        field: PreparedCombatField | None = None,
        formations: tuple[PreparedFormation, ...] = (),
        pace_percent: float | None = None,
        event_capture_filter: frozenset[str] | None = None,
    ) -> CombatResult:
        """跑一场。

        `pace_percent` 是**给判据用的节奏钉子**：传了就按这个百分比定输出倍率，不看地形、
        也不看无相曲线——标准探针要固定节奏，免得以后调地势把观测带偏。正式对局不传。
        """

        if not left or not right:
            raise ValueError("战斗双方都必须至少有一名参战者")
        ids = [str(value.id).strip() for value in (*left, *right)]
        if any(not value for value in ids) or len(ids) != len(set(ids)):
            raise ValueError("参战者 ID 必须非空且不可重复")
        left_fighters = [self._build_fighter(value) for value in left]
        right_fighters = [self._build_fighter(value) for value in right]
        # 归属转换可能把原始队伍清空；保留开始时的首位对象用于摘要字段。
        left_anchor = left_fighters[0]
        right_anchor = right_fighters[0]
        self._share_inventories(left_fighters)
        self._share_inventories(right_fighters)
        runtime_field = self._build_field(field, (*left_fighters, *right_fighters))
        self.damage = self._battle_damage(pace_percent=pace_percent)
        runtime_formations = [self._build_formation(value) for value in formations]
        context = BattleContext(
            rng=random.Random(int(seed)),
            left=left_fighters[0],
            right=right_fighters[0],
            medicine_definitions=medicine_definitions,
            medicine_selection_strategy=medicine_selection_strategy,
            field=runtime_field,
            left_team=left_fighters,
            right_team=right_fighters,
            formations=runtime_formations,
            event_capture_filter=event_capture_filter,
            event_capture_zero_change_kinds=(
                frozenset(
                    str(definition.get("恢复后事件") or "资源恢复后")
                    for definition in self._resource_definitions.values()
                )
                | {"状态层数变化后", "行动条变化后"}
                if event_capture_filter is not None
                else frozenset()
            ),
        )
        context.engine = self
        context.action_progress = {fighter.id: 0.0 for fighter in context.fighters}
        if context.field is not None:
            self._form_field(context)
        self._form_formations(context)
        context.event(
            "战斗开始",
            context.left,
            context.right,
            f"{'、'.join (value .name for value in left_fighters )}与{'、'.join (value .name for value in right_fighters )}进入战斗",
            values={
                "左方": [value.id for value in left_fighters],
                "右方": [value.id for value in right_fighters],
            },
        )
        self._run_action_loop(context, action_limit)
        left_alive = [
            value
            for value in context.left_team
            if value.alive and value.counts_for_victory
        ]
        right_alive = [
            value
            for value in context.right_team
            if value.alive and value.counts_for_victory
        ]
        draw = bool(left_alive) == bool(right_alive)
        context.event(
            "战斗结束",
            context.left,
            context.right,
            (
                "战斗未分胜负"
                if draw
                else f"{'、'.join (value .name for value in left_alive or right_alive )}取胜"
            ),
            values={
                "结果": "未分胜负" if draw else "分出胜负",
                "行动数": context.action_number,
            },
        )
        left_results = tuple(self._fighter_result(value) for value in context.left_team)
        right_results = tuple(
            self._fighter_result(value) for value in context.right_team
        )
        return CombatResult(
            # 归属转换可能让一方队伍为空；摘要字段保留原始首位，
            # 队伍字段仍如实反映战斗结束时的实际阵营。
            left=left_results[0] if left_results else self._fighter_result(left_anchor),
            right=(
                right_results[0]
                if right_results
                else self._fighter_result(right_anchor)
            ),
            actions=context.action_number,
            events=tuple(context.events),
            total_event_count=context.event_count,
            diagnostics=tuple(context.trigger_misses),
            trigger_activations=sum(context.battle_trigger_counts.values()),
            left_team=left_results,
            right_team=right_results,
            field=self._field_result(context),
            formations=tuple(
                self._formation_result(value) for value in context.formations
            ),
        )

    def _run_action_loop(self, context: BattleContext, action_limit: int) -> None:
        """按行动序轮转出手，直到一方全灭或达到行动上限。"""

        limit = max(1, int(action_limit))
        while context.both_sides_alive and context.action_number < limit:
            actor = self._next_actor(context)
            if actor is None:
                break
            if not actor.alive or not context.both_sides_alive:
                continue
            context.turn_number += 1
            context.action_number += 1
            context.trigger_counts.clear()
            context.saved_results.clear()
            with self.root_chain(context):
                self._take_action(context, actor)

    @staticmethod
    def _share_inventories(fighters: list[Fighter]) -> None:
        groups: dict[str, list[Fighter]] = {}
        for fighter in fighters:
            if fighter.inventory_owner_id:
                groups.setdefault(fighter.inventory_owner_id, []).append(fighter)
        for owner_id, members in groups.items():
            declared = [
                dict(member.inventory) for member in members if member.inventory
            ]
            if declared and any(value != declared[0] for value in declared[1:]):
                raise ValueError(f"同一库存归属提交了不同库存快照：{owner_id }")
            shared = declared[0] if declared else {}
            for member in members:
                member.inventory = shared

    def _formation_base_cycle(self) -> int:
        """阵法轮转的**基准周期**，来自 `时序.json -> 阵法轮转.基准周期`。

        这个数原先写死在这里（`math.ceil(12 * …)`）。它是负载节奏的数——各品级靠
        `传导` 缩放它，黄/玄/地/天分别是 1.0/1.45/2.1/3.05，于是首轮落在
        第 12/9/6/4 行动——所以它和 `伤害.json` 的那几个闸是同一类东西，放数据里。
        """

        section = self.catalog.timing.get("阵法轮转") or {}
        return max(1, int(section.get("基准周期", 12)))

    def _build_formation(self, definition: PreparedFormation) -> RuntimeFormation:
        interval = max(
            1,
            math.ceil(
                self._formation_base_cycle()
                / max(1.0, definition.transmission)
            ),
        )
        return RuntimeFormation(definition, definition.capacity, interval)

    def _form_formations(self, context: BattleContext) -> None:
        for formation in sorted(
            context.formations,
            key=lambda value: (
                value.definition.side,
                value.definition.position,
                value.definition.formation_id,
            ),
        ):
            formation.target_policy = (
                formation.definition.target_policy
                or context.rng.choice(FORMATION_TARGET_POLICIES)
            )
            context.event(
                "阵法展开",
                context.left if formation.side == 0 else context.right,
                context.right if formation.side == 0 else context.left,
                f"{formation .definition .name }以{formation .definition .grade }品展开",
                values={
                    "阵法编号": formation.definition.instance_id
                    or formation.definition.formation_id,
                    "阵法模板": formation.definition.formation_id,
                    "阵法名称": formation.definition.name,
                    "品级": formation.definition.grade,
                    "方位": formation.definition.position,
                    "主人": formation.definition.owner_group,
                    "阵基承载": formation.definition.capacity,
                    "阵眼冲击": formation.definition.impact,
                    "节点数量": formation.definition.nodes,
                },
            )

    @staticmethod
    def _formation_result(value: RuntimeFormation) -> CombatFormationResult:
        return CombatFormationResult(
            formation_id=value.definition.formation_id,
            instance_id=value.definition.instance_id or value.definition.formation_id,
            name=value.definition.name,
            grade=value.definition.grade,
            side=value.definition.side,
            position=value.definition.position,
            capacity=round(value.definition.capacity, 3),
            remaining_capacity=round(max(0.0, value.remaining_capacity), 3),
            impact=round(value.definition.impact, 3),
            nodes=value.definition.nodes,
            rotations=value.rotations,
            collapsed=value.collapsed,
            owner_group=value.definition.owner_group,
        )

    def _battle_damage(self, pace_percent: float | None = None) -> DamageEngine:
        """使用固定伤害规则；可选倍率仅供测试工具控制场景。"""

        rules = dict(self.catalog.damage_rules)
        # **输出倍率 = `伤害.json` 里那一个数，直接、固定，不乘任何东西。**
        # 原实现是 `基准 × 地形节奏`（有名地势按特色倍率、无名之地按等级递增），现已按负责人
        # 口径拆掉：那是个「开关」，只会掩饰数值本身没调好的问题（同一场仗因为站在哪就快慢不同，
        # 调平衡时看不见真因）。地形的战斗语义从此为空，`地形.json` 里那张倍率表一并移除。
        # `pace_percent` 只留给**判据/工具**钉死节奏用（正式战斗永不传，见 `simulate_teams`）。
        base = float(rules.get("输出倍率", 100))
        rules["输出倍率"] = (
            base if pace_percent is None else base * float(pace_percent) / 100.0
        )
        return DamageEngine(rules, self.catalog.attributes)

    @staticmethod
    def _build_field(
        definition: PreparedCombatField | None,
        fighters: tuple[Fighter, ...],
    ) -> RuntimeCombatField | None:
        if definition is None:
            return None
        health_basis = sum(
            fighter.health_max for fighter in fighters if fighter.counts_for_victory
        )
        source = Fighter(
            id=f"战场环境:{definition .environment_id }",
            name=definition.name,
            attributes={
                "血气上限": 1,
                "精神上限": 0,
                "护盾上限": 0,
                "攻击": 0,
                "防御": 0,
                "速度": 1,
            },
            health=1,
            spirit=0,
            combatant_type="战场环境",
            side=-1,
            can_act=False,
            counts_for_victory=False,
        )
        return RuntimeCombatField(
            definition=definition,
            source=source,
            health_basis=max(1.0, health_basis),
        )

    def _form_field(self, context: BattleContext) -> None:
        field = context.field
        if field is None:
            return
        context.mark_listener_index_dirty()
        self._run_effects(
            context,
            field.source,
            context.left,
            field.stage.entry_abilities,
            1.0,
        )
        definition = field.definition
        context.event(
            "战场形成",
            field.source,
            context.left,
            f"{definition .name }形成，当前地势为{field .stage .name }",
            values={
                "环境编号": definition.environment_id,
                "环境": definition.name,
                "阶段": field.stage.name,
                "承载基准": field.health_basis,
                "场景": definition.scene,
            },
        )

    def _absorb_field_damage(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        amount: float,
    ) -> None:
        field = context.field
        if field is None or source.combatant_type == "战场环境" or amount <= 0:
            return
        field.accumulated_damage += float(amount)
        context.event(
            "地势承伤后",
            field.source,
            target,
            f"{field .definition .name }承受战斗余波 {amount :.3f}",
            amount,
            values={
                "环境编号": field.definition.environment_id,
                "阶段": field.stage.name,
                "本次承伤": amount,
                "累计承伤": field.accumulated_damage,
                "承载基准": field.health_basis,
                "承伤比例": field.damage_ratio,
            },
        )
        while field.stage_index + 1 < len(field.definition.stages):
            next_stage = field.definition.stages[field.stage_index + 1]
            if field.damage_ratio < next_stage.threshold:
                break
            previous = field.stage
            context.event(
                "地势变化前",
                field.source,
                target,
                f"{field .definition .name }将由{previous .name }转为{next_stage .name }",
                values={
                    "环境编号": field.definition.environment_id,
                    "原阶段": previous.name,
                    "新阶段": next_stage.name,
                    "累计承伤": field.accumulated_damage,
                    "承伤比例": field.damage_ratio,
                },
            )
            field.stage_index += 1
            context.mark_listener_index_dirty()
            context.begin_result_batch(
                f"环境阶段:{field.definition.environment_id}:{field.stage_index}"
            )
            try:
                self._run_effects(
                    context,
                    field.source,
                    target,
                    field.stage.entry_abilities,
                    1.0,
                )
            finally:
                merged = context.end_result_batch()
                if merged is not None:
                    context.pending_results.append(merged)
            context.event(
                "地势变化后",
                field.source,
                target,
                f"{field .definition .name }进入{field .stage .name }",
                values={
                    "环境编号": field.definition.environment_id,
                    "原阶段": previous.name,
                    "新阶段": field.stage.name,
                    "累计承伤": field.accumulated_damage,
                    "承伤比例": field.damage_ratio,
                },
            )

    @staticmethod
    def _field_result(context: BattleContext) -> CombatFieldResult | None:
        field = context.field
        if field is None:
            return None
        definition = field.definition
        return CombatFieldResult(
            environment_id=definition.environment_id,
            name=definition.name,
            scene=definition.scene,
            origin=definition.origin,
            xy=definition.xy,
            altitude=definition.altitude,
            terrain=definition.terrain,
            stage_index=field.stage_index,
            stage_name=field.stage.name,
            accumulated_damage=round(field.accumulated_damage, 3),
            health_basis=round(field.health_basis, 3),
        )

    def _expire_form(self, context: BattleContext, actor: Fighter) -> None:
        """形态到期：回到「本相」，把临时属性变化撤掉。

        `切换形态` 的 `属性变化` 是**战场内的临时加成**，不是角色成长；给了
        `持续行动` 的形态到点自动回，`0` 表示不自动回（老数据行为不变）。
        """

        if int(getattr(actor, "form_remaining", 0)) <= 0:
            return
        actor.form_remaining = int(actor.form_remaining) - 1
        if actor.form_remaining > 0:
            return
        for key, value in actor.form_modifiers.items():
            actor.attributes[key] = actor.attributes.get(key, 0.0) - value
        actor.form_modifiers = {}
        before = actor.form
        actor.form = "本相"
        if actor.base_form_skills is not None:
            actor.skills = copy_skills(actor.base_form_skills)
            actor.base_form_skills = None
        context.event(
            "行动开始",
            actor,
            actor,
            f"{actor .name }的[{before }]到点散去",
            values={
                "行动": context.action_number,
                "行动者": actor.id,
                "形态": actor.form,
            },
        )

    def _take_action(self, context: BattleContext, actor: Fighter) -> None:
        # 仅持有者自己的主行动刷新其预算；其他人的行动、追加攻击不刷新。
        context.support_window = {
            key: value
            for key, value in context.support_window.items()
            if key[0] != actor.id
        }
        self._expire_form(context, actor)
        target = context.opponent_of(actor)
        context.event(
            "行动开始",
            actor,
            actor,
            f"{actor .name }开始行动",
            values={"行动": context.action_number, "行动者": actor.id},
        )
        self._recover_at_action_start(context, actor)
        self._tick_cooldowns(context, actor)
        if not self._action_restricted(context, actor, "使用丹药"):
            self._use_medicine(context, actor)
        intent = self._decide_action(context, actor, target)
        context.action_intent = intent
        planned_target = context.fighter_by_id(intent.target_combatant_id) or target
        decision = context.event(
            "行动决策前",
            actor,
            planned_target,
            f"{actor .name }准备行动",
            values={
                "行动者": actor.id,
                "行动类型": intent.action,
                "技能键": intent.skill_key,
                "目标ID": intent.target_combatant_id,
            },
        )
        if decision is not None:
            intent.cancelled = intent.cancelled or decision.cancelled
            intent.target_combatant_id = decision.target.id
        context.event(
            "行动决策后",
            actor,
            decision.target if decision is not None else planned_target,
            f"{actor .name }确定行动",
            values={
                "行动者": actor.id,
                "行动类型": intent.action,
                "技能键": intent.skill_key,
                "目标ID": intent.target_combatant_id,
            },
        )
        actual_target = context.fighter_by_id(intent.target_combatant_id) or target
        context.begin_result_batch(
            f"行动:{context.action_number}:{actor.id}:{intent.action}"
        )
        try:
            if intent.cancelled or self._action_restricted(context, actor, "行动"):
                context.event(
                    "行动跳过后",
                    actor,
                    actor,
                    f"{actor .name }未能行动",
                    values={"行动者": actor.id, "行动类型": intent.action},
                )
            else:
                skill = (
                    self._skill_by_key(actor, intent.skill_key)
                    if intent.action == "技能"
                    else None
                )

                pre_paid = False
                pre_snapshot: object | None = None
                paid_spirit_cost: float | None = None

                def resolve_behavior() -> None:
                    if intent.action == "技能":
                        uses_before = skill.uses if skill is not None else 0
                        succeeded = self._cast_skill(
                            context,
                            actor,
                            actual_target,
                            skill,
                            pre_paid=pre_paid,
                            pre_snapshot=pre_snapshot,
                            paid_spirit_cost=paid_spirit_cost,
                        )
                        if skill is not None and skill.uses > uses_before:
                            self._advance_skill_cursor(actor, skill)
                        if not succeeded:
                            self._basic_attack(context, actor, actual_target)
                    else:
                        self._basic_attack(context, actor, actual_target)

                response_id = (
                    skill.response_id
                    if skill is not None and skill.response_id
                    else 99999
                )
                entry = ResponseEntry(
                    entry_id=(
                        f"主动:{context.action_number}:{actor.id}:"
                        f"{intent.skill_key or intent.action}"
                    ),
                    owner_id=actor.id,
                    response_id=response_id,
                    name=skill.name if skill is not None else "普通攻击",
                    available=lambda: actual_target.alive,
                    resolve=resolve_behavior,
                )
                previous_response_id = context.current_response_id
                previous_response_entry = context.current_response_entry
                previous_order = context.current_response_order
                context.current_response_id = response_id
                context.current_response_entry = entry.entry_id
                context.current_response_order = entry.entry_id
                pre_kind = ""
                pre_facts: dict[str, Any] = {}
                if (
                    skill is not None
                    and not skill.extreme
                    and self._skill_cast_allowed(context, actor, skill)
                ):
                    pre_kind = "技能施放前"
                    pre_facts = {
                        "技能": skill.name,
                        "技能键": skill.key,
                        "行动者": actor.id,
                        "目标ID": actual_target.id,
                    }
                elif skill is None:
                    pre_kind = "普通攻击前"
                    pre_facts = {
                        "行动类型": "普通攻击",
                        "行动者": actor.id,
                        "目标ID": actual_target.id,
                    }
                if (
                    pre_kind
                    and skill is not None
                    and not skill.extreme
                    and self._skill_cast_allowed(context, actor, skill)
                ):
                    paid_spirit_cost = self._skill_spirit_cost(actor, skill)
                    pre_snapshot = (
                        self._transaction_snapshot(context)
                        if skill.rollback_on_failure
                        or (paid_spirit_cost > 0 or skill.costs)
                        else None
                    )
                    pre_paid = self._pay_skill_costs(
                        context,
                        actor,
                        actual_target,
                        skill,
                        paid_spirit_cost,
                        pre_snapshot,
                        ignore_cost=False,
                    )
                pre_entries = (
                    self._active_pre_entries(
                        context, actor, actual_target, pre_kind, pre_facts
                    )
                    if pre_kind and (skill is None or pre_paid)
                    else ()
                )
                if skill is not None and skill.extreme:
                    previous_suppress = context.suppress_result_windows
                    context.suppress_result_windows = True
                    try:
                        resolve_behavior()
                    finally:
                        context.suppress_result_windows = previous_suppress
                        context.pending_results.clear()
                else:
                    root_id = self._new_chain_root(context)
                    chain = ResponseChain(context.rng, root_id=root_id, window="主动")
                    self._register_chain(context, chain)
                    if not chain.activate(entry, state=pre_facts):
                        resolve_behavior()
                    else:
                        for pre_entry in ResponseWindow(context.rng).order(pre_entries):
                            if not chain.activate(pre_entry, state=pre_facts):
                                break
                        previous_suppress_pre = context.suppress_pre_chain_kind
                        if pre_entries:
                            context.suppress_pre_chain_kind = pre_kind
                        previous_chain = context.current_chain
                        previous_state = context.current_chain_state
                        previous_window = context.current_chain_window
                        context.current_chain = chain
                        context.current_chain_window = "主动"
                        try:
                            chain.resolve(
                                before_link=lambda link: self._bind_chain_state(
                                    context, link
                                ),
                                on_skip=lambda link: self._record_response_skip(
                                    context, link
                                ),
                            )
                        finally:
                            context.current_chain = previous_chain
                            context.current_chain_state = previous_state
                            context.current_chain_window = previous_window
                            context.suppress_pre_chain_kind = previous_suppress_pre
                context.current_response_id = previous_response_id
                context.current_response_entry = previous_response_entry
                context.current_response_order = previous_order
        finally:
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)
            self._drain_result_windows(context)
        self._resolve_extreme_responses(context)
        context.action_intent = None
        self._advance_lifecycles(context, actor)
        context.event(
            "行动结束",
            actor,
            actual_target,
            f"{actor .name }结束行动",
            values={"行动": context.action_number, "行动者": actor.id},
        )
        self._rotate_formations(context)
        self._drain_result_windows(context)

    def _resolve_extreme_responses(self, context: BattleContext) -> None:
        """极应对：当前行动链结束后，链外按触发顺序直接结算。"""

        if not context.pending_extreme_responses:
            return
        previous_suppress = context.suppress_result_windows
        context.suppress_result_windows = True
        try:
            processed = 0
            while context.pending_extreme_responses and processed < MAX_CHAIN_LINKS:
                callbacks = tuple(context.pending_extreme_responses)
                context.pending_extreme_responses.clear()
                for owner_id, callback in callbacks:
                    owner = context.fighter_by_id(owner_id)
                    if owner is None or not owner.alive:
                        continue
                    callback()
                    processed += 1
                    if processed >= MAX_CHAIN_LINKS:
                        break
        finally:
            context.pending_extreme_responses.clear()
            context.pending_results.clear()
            context.suppress_result_windows = previous_suppress

    def _reaction_response_entries(
        self,
        context: BattleContext,
        owner: Fighter,
        target: Fighter,
        reaction: ResponseEntry,
    ) -> tuple[EventFrame, tuple[ResponseEntry, ...]]:
        """应对新根链的应式响应窗口；当前只收真意来源。"""

        frame = EventFrame(
            "应对发动后",
            owner,
            target,
            {
                "应对": reaction.name,
                "响应ID": reaction.response_id,
                "来源": owner.id,
                "目标": target.id,
            },
            set(),
        )
        pairs = [
            (index, raw)
            for index, raw in enumerate(
                self._compiled_listeners(context).get("应对发动后", ())
            )
            if len(raw) >= 19 and str(raw[18]) == "真意"
        ]
        if not pairs:
            return frame, ()
        return frame, self._event_response_entries(context, frame, pairs)

    def _run_reaction_listeners(
        self, context: BattleContext, frame: EventFrame, pairs: Any
    ) -> None:
        """功法类型=应对：条件满足时各自另开一条链，不并入当前事件链。"""

        ordered: list[tuple[int, Any]] = []
        for pair in pairs:
            node = pair[1][6] if len(pair[1]) > 6 else {}
            try:
                response_id = int(node.get("响应ID") or 99999)
            except (TypeError, ValueError):
                response_id = 99999
            ordered.append((response_id, pair))
        ordered.sort(key=lambda value: value[0])
        # 同响应ID随机；应对各自另开根链，不并入当前事件链。
        start = 0
        while start < len(ordered):
            end = start + 1
            while end < len(ordered) and ordered[end][0] == ordered[start][0]:
                end += 1
            if end - start > 1:
                group = [pair for _, pair in ordered[start:end]]
                context.rng.shuffle(group)
                ordered[start:end] = [(ordered[start][0], pair) for pair in group]
            start = end
        for _response_id, pair in ordered:
            entries = self._event_response_entries(context, frame, [pair])
            for entry in ResponseWindow(context.rng).order(entries):
                root_id = self._new_chain_root(context)
                chain = ResponseChain(context.rng, root_id=root_id, window="应对")
                self._register_chain(context, chain)
                if not chain.activate(entry, state=frame.facts):
                    continue
                response_owner = context.fighter_by_id(entry.owner_id) or frame.source
                response_frame, responders = self._reaction_response_entries(
                    context, response_owner, frame.target, entry
                )
                for responder in responders:
                    if not chain.activate(responder, state=response_frame.facts):
                        break
                context.event_count += 1
                context.record_event_kind("应对发动后")
                context.events.append(
                    BattleEvent(
                        turn=context.action_number,
                        kind="应对发动后",
                        source=response_owner.name,
                        target=frame.target.name,
                        text=f"{entry.name}发动后",
                        amount=0,
                        values={
                            "应对": entry.name,
                            "响应ID": entry.response_id,
                            "来源": response_owner.id,
                            "目标": frame.target.id,
                            "原事件": frame.kind,
                        },
                        tags=("应对",),
                        ability=context.current_ability,
                        source_id=response_owner.id,
                        target_combatant_id=frame.target.id,
                    )
                )
                if responders:
                    context.event_stack.append(response_frame)
                    context.event_depth += 1
                previous_chain = context.current_chain
                previous_state = context.current_chain_state
                previous_window = context.current_chain_window
                previous_order = context.current_response_order
                context.current_response_order = entry.entry_id
                context.current_chain = chain
                context.current_chain_window = "应对"
                try:
                    chain.resolve(
                        before_link=lambda link: self._bind_chain_state(context, link),
                        on_skip=lambda link: self._record_response_skip(context, link),
                    )
                finally:
                    context.current_chain = previous_chain
                    context.current_chain_state = previous_state
                    context.current_chain_window = previous_window
                    context.current_response_order = previous_order
                    if responders:
                        context.event_stack.pop()
                        context.event_depth -= 1

    def _run_war_pill_effect(
        self,
        context: BattleContext,
        frame: EventFrame,
        owner: Fighter,
        raw: Any,
    ) -> None:
        """战丹：一次性触发，效果不可响应，结果窗口可响应。"""

        activation = raw[13]
        status_name = str(raw[4])
        for status in tuple(owner.statuses):
            if status.name != status_name:
                continue
            owner.statuses.remove(status)
            self._sync_derived_attack(owner)
            context.mark_listener_index_dirty()
            context.event(
                "移除状态后",
                owner,
                owner,
                f"{status_name}耗尽",
                values={"状态": status_name, "原因": "战丹触发"},
            )
            break
        saved_batch = context.isolate_result_batch()
        merged = None
        try:
            context.begin_result_batch(
                f"战丹:{context.action_number}:{owner.id}:{activation}"
            )
            previous_ability = context.current_ability
            previous_instance = context.current_build_instance
            previous_composition = context.current_element_composition
            previous_window = context.current_chain_window
            context.current_chain_window = "战丹"
            context.current_ability = raw[4]
            context.current_build_instance = raw[5]
            context.current_element_composition = dict(raw[7])
            context.trigger_stack.add(activation)
            try:
                self._run_effects(
                    context,
                    owner,
                    frame.target,
                    raw[11],
                    1.0,
                    event_amount=frame.amount,
                    event_values=frame.facts,
                    tags=tuple(frame.tags),
                )
            finally:
                context.trigger_stack.discard(activation)
                context.current_ability = previous_ability
                context.current_build_instance = previous_instance
                context.current_element_composition = previous_composition
                context.current_chain_window = previous_window
            merged = context.end_result_batch()
        finally:
            context.restore_result_batch(saved_batch)
        if merged is not None:
            context.pending_results.append(merged)
        self._drain_result_windows(context)

    def _run_internal_listeners(
        self, context: BattleContext, frame: EventFrame, pairs: Any
    ) -> None:
        """物品/状态/战场环境的链外触发：事件链后直接执行，不进入响应链。"""

        for _position, raw in pairs:
            if len(raw) < 20:
                continue
            source_category = str(raw[18])
            if source_category in {"功法", "真意"}:
                continue
            node = raw[6]
            owner = raw[1]
            if not owner.alive:
                continue
            parties = {
                "来源": frame.source,
                "承受者": frame.target,
                "行动者": frame.source,
            }
            if not self._listener_relation_matches(owner, node, parties):
                continue
            activation = raw[13]
            conditions = raw[8]
            if conditions and not self._conditions_allow(
                context,
                owner,
                frame.target,
                conditions,
                frame.amount,
                frame.facts,
                tuple(frame.tags),
            ):
                continue
            per_action = raw[9]
            per_battle = raw[10]
            if per_action and context.trigger_counts.get(activation, 0) >= per_action:
                self._note_trigger_miss(context, node, activation, "每回合次数已满")
                continue
            if (
                per_battle
                and context.battle_trigger_counts.get(activation, 0) >= per_battle
            ):
                self._note_trigger_miss(context, node, activation, "每场次数已满")
                continue
            context.trigger_counts[activation] = (
                context.trigger_counts.get(activation, 0) + 1
            )
            context.battle_trigger_counts[activation] = (
                context.battle_trigger_counts.get(activation, 0) + 1
            )
            if source_category == "战丹":
                self._run_war_pill_effect(context, frame, owner, raw)
                continue
            previous_ability = context.current_ability
            previous_instance = context.current_build_instance
            previous_composition = context.current_element_composition
            context.current_ability = raw[4]
            context.current_build_instance = raw[5]
            context.current_element_composition = dict(raw[7])
            context.trigger_stack.add(activation)
            try:
                self._run_effects(
                    context,
                    owner,
                    frame.target,
                    raw[11],
                    1.0,
                    event_amount=frame.amount,
                    event_values=frame.facts,
                    tags=tuple(frame.tags),
                )
            finally:
                context.trigger_stack.discard(activation)
                context.current_ability = previous_ability
                context.current_build_instance = previous_instance
                context.current_element_composition = previous_composition

    def _result_entry_available(
        self,
        context: BattleContext,
        owner: Fighter,
        source: Fighter,
        target: Fighter,
        node: Mapping[str, Any],
        conditions: object,
        facts: Mapping[str, Any],
        amount: float,
        tags: tuple[str, ...],
    ) -> bool:
        state = context.current_chain_state or facts
        target = self._state_target(context, state, target)
        if not owner.alive:
            context.skip_reason = "持有者已死亡"
            return False
        if not target.alive:
            context.skip_reason = "目标已死亡"
            return False
        if not source.alive:
            context.skip_reason = "来源已死亡"
            return False
        parties = {"来源": source, "承受者": target, "行动者": source}
        if not self._listener_relation_matches(owner, node, parties):
            context.skip_reason = "来源/目标关系已变化"
            return False
        if conditions and not self._conditions_allow(
            context, owner, target, conditions, amount, state, tags
        ):
            context.skip_reason = "发动条件不再满足"
            return False
        return True

    @staticmethod
    def _new_chain_root(context: BattleContext) -> int:
        context.chain_root_serial += 1
        context.current_root_chain_id = context.chain_root_serial
        context.root_chains[context.current_root_chain_id] = RootChain(
            context.current_root_chain_id
        )
        return context.current_root_chain_id

    @staticmethod
    def _register_chain(context: BattleContext, chain: ResponseChain) -> None:
        root = context.root_chains.get(chain.root_id)
        if root is None:
            root = RootChain(chain.root_id)
            context.root_chains[chain.root_id] = root
        root.add_window(chain)

    @staticmethod
    def _note_trigger_miss(
        context: BattleContext,
        node: Mapping[str, Any],
        activation: str,
        reason: str,
    ) -> None:
        if len(context.trigger_misses) >= 64:
            return
        name = str(node.get("名称") or "")
        context.trigger_misses.append(
            {
                "响应条目": activation,
                "名称": name,
                "原因": reason,
                "说明": f"[{name or '响应'}]未进入响应链：{reason}",
            }
        )

    @staticmethod
    def _record_response_skip(context: BattleContext, link: object) -> None:
        """把“这一节为什么没执行”写进战报，不触发新事件链。"""

        entry = getattr(link, "entry", None)
        if entry is None:
            return
        owner = context.fighter_by_id(str(entry.owner_id))
        state = getattr(link, "input_state", {}) or {}
        skip_target_combatant_id = ""
        for key in ("目标", "目标ID", "承受者"):
            if state.get(key):
                skip_target_combatant_id = str(state[key])
                break
        target = (
            context.fighter_by_id(skip_target_combatant_id)
            if skip_target_combatant_id
            else None
        )
        context.event_count += 1
        context.record_event_kind("响应跳过")
        context.events.append(
            BattleEvent(
                turn=context.action_number,
                kind="响应跳过",
                source=owner.name if owner is not None else str(entry.owner_id),
                target=(
                    target.name if target is not None else skip_target_combatant_id
                ),
                text=f"{entry.name}未执行：{context.skip_reason or '条件或目标不再满足'}",
                amount=0,
                values={
                    "响应条目": entry.entry_id,
                    "响应ID": entry.response_id,
                    "原因": context.skip_reason or "条件或目标不再满足",
                },
                tags=(),
                ability=context.current_ability,
                source_id=str(entry.owner_id),
                target_combatant_id=skip_target_combatant_id,
            )
        )
        context.skip_reason = ""

    @staticmethod
    def _bind_chain_state(context: BattleContext, link: object) -> None:
        context.current_chain_state = dict(getattr(link, "input_state", {}) or {})

    def _active_pre_entries(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        kind: str,
        facts: Mapping[str, Any],
    ) -> tuple[ResponseEntry, ...]:
        """收集主动行为前置事件的卡牌响应，准备加入主动链。"""

        frame = EventFrame(kind, actor, target, dict(facts), set())
        pairs = [
            (index, raw)
            for index, raw in enumerate(self._compiled_listeners(context).get(kind, ()))
            if len(raw) >= 19
            and str(raw[18]) in {"功法", "真意"}
            and not (len(raw) >= 20 and str(raw[19]) == "应对")
        ]
        if not pairs:
            return ()
        return self._event_response_entries(context, frame, pairs)

    def _state_target(
        self,
        context: BattleContext,
        state: Mapping[str, Any],
        fallback: Fighter,
    ) -> Fighter:
        """链尾状态里的目标优先；没有目标事实时回退到原事件帧。"""

        for key in ("目标", "目标ID", "承受者"):
            value = state.get(key)
            if value:
                fighter = context.fighter_by_id(str(value))
                if fighter is not None:
                    return fighter
        return fallback

    def _event_entry_available(
        self,
        context: BattleContext,
        owner: Fighter,
        frame: EventFrame,
        node: Mapping[str, Any],
        conditions: object,
    ) -> bool:
        """结算前重检：持有者/目标/关系/条件，任一不满足只跳过该链节。"""

        state = context.current_chain_state or frame.facts
        target = self._state_target(context, state, frame.target)
        if not owner.alive:
            context.skip_reason = "持有者已死亡"
            return False
        if not target.alive:
            context.skip_reason = "目标已死亡"
            return False
        parties = {
            "来源": frame.source,
            "承受者": target,
            "行动者": frame.source,
        }
        if not self._listener_relation_matches(owner, node, parties):
            context.skip_reason = "来源/目标关系已变化"
            return False
        if conditions and not self._conditions_allow(
            context,
            owner,
            target,
            conditions,
            frame.amount,
            state,
            tuple(frame.tags),
        ):
            context.skip_reason = "发动条件不再满足"
            return False
        return True

    def _event_response_entries(
        self, context: BattleContext, frame: EventFrame, pairs: Any
    ) -> tuple[ResponseEntry, ...]:
        """事件窗口：在事件结算体内先跑带响应ID的应式。"""

        entries: list[ResponseEntry] = []
        seen: set[str] = set()
        context.response_chain_counts.clear()
        context.response_chain_source_counts.clear()
        parties = {"来源": frame.source, "承受者": frame.target, "行动者": frame.source}
        for _position, raw in pairs:
            if len(raw) < 15:
                continue
            node = raw[6]
            response_id = node.get("响应ID")
            if (
                response_id is None
                or str(node.get("响应方式") or "结果窗口") != "事件窗口"
            ):
                continue
            owner = raw[1]
            activation = raw[13]
            if not owner.alive:
                self._note_trigger_miss(context, node, activation, "持有者已死亡")
                continue
            if not self._listener_relation_matches(owner, node, parties):
                self._note_trigger_miss(context, node, activation, "关系不匹配")
                continue
            if activation in seen:
                continue
            conditions = raw[8]
            if conditions and not self._conditions_allow(
                context,
                owner,
                frame.target,
                conditions,
                frame.amount,
                frame.facts,
                tuple(frame.tags),
            ):
                self._note_trigger_miss(context, node, activation, "条件不满足")
                continue
            chain_limit = int(raw[15] if len(raw) > 15 else 1)
            if (
                chain_limit
                and context.response_chain_counts.get(activation, 0) >= chain_limit
            ):
                self._note_trigger_miss(context, node, activation, "同一连锁次数已满")
                continue
            source_limit = int(raw[17] if len(raw) > 17 else 0)
            source_key = (activation, frame.source.id)
            if (
                source_limit
                and context.response_chain_source_counts.get(source_key, 0)
                >= source_limit
            ):
                self._note_trigger_miss(context, node, activation, "同源连链次数已满")
                continue
            per_action = raw[9]
            per_battle = raw[10]
            if per_action and context.trigger_counts.get(activation, 0) >= per_action:
                self._note_trigger_miss(context, node, activation, "每回合次数已满")
                continue
            if (
                per_battle
                and context.battle_trigger_counts.get(activation, 0) >= per_battle
            ):
                self._note_trigger_miss(context, node, activation, "每场次数已满")
                continue
            response_id = int(response_id)
            if not 1 <= response_id <= 99999:
                continue
            if not context.consume_response_budget():
                self._note_trigger_miss(context, node, activation, "响应预算已满")
                continue
            seen.add(activation)
            context.response_chain_counts[activation] = (
                context.response_chain_counts.get(activation, 0) + 1
            )
            if source_limit:
                context.response_chain_source_counts[source_key] = (
                    context.response_chain_source_counts.get(source_key, 0) + 1
                )
            context.trigger_counts[activation] = (
                context.trigger_counts.get(activation, 0) + 1
            )
            context.battle_trigger_counts[activation] = (
                context.battle_trigger_counts.get(activation, 0) + 1
            )
            effects = raw[11]
            source_ability = raw[4]
            build_instance = raw[5]
            composition = raw[7]

            def resolve(
                *,
                owner=owner,
                effects=effects,
                activation=activation,
                source_ability=source_ability,
                build_instance=build_instance,
                composition=composition,
            ) -> None:
                previous_ability = context.current_ability
                previous_instance = context.current_build_instance
                previous_composition = context.current_element_composition
                previous_response_id = context.current_response_id
                previous_response_entry = context.current_response_entry
                context.current_response_id = response_id
                context.current_response_entry = (
                    f"事件:{frame.kind}:{activation}:{response_id}"
                )
                context.current_ability = source_ability
                context.current_build_instance = build_instance
                context.current_element_composition = dict(composition)
                context.trigger_stack.add(activation)
                try:
                    state = context.current_chain_state or frame.facts
                    self._run_effects(
                        context,
                        owner,
                        self._state_target(context, state, frame.target),
                        effects,
                        1.0,
                        event_amount=frame.amount,
                        event_values=state,
                        tags=tuple(frame.tags),
                    )
                finally:
                    context.trigger_stack.discard(activation)
                    context.current_ability = previous_ability
                    context.current_build_instance = previous_instance
                    context.current_element_composition = previous_composition
                    context.current_response_id = previous_response_id
                    context.current_response_entry = previous_response_entry

            entry = ResponseEntry(
                entry_id=f"事件:{frame.kind}:{activation}:{response_id}",
                owner_id=owner.id,
                response_id=response_id,
                name=str(node.get("名称") or frame.kind),
                seals_chain=bool(node.get("封链"))
                or (
                    str(node.get("极") or "普通") == "极"
                    and len(raw) > 18
                    and str(raw[18]) == "真意"
                ),
                available=lambda: self._event_entry_available(
                    context, owner, frame, node, conditions
                ),
                resolve=resolve,
            )
            if (
                str(node.get("极") or "普通") == "极"
                and len(raw) > 18
                and str(raw[18]) == "功法"
            ):
                context.pending_extreme_responses.append((owner.id, entry.resolve))
            else:
                entries.append(entry)
        return tuple(entries)

    def entries_for(
        self, context: BattleContext, merged: Mapping[str, Any]
    ) -> tuple[ResponseEntry, ...]:
        """把带响应ID的监听翻译成结果窗口候选。"""

        entries: list[ResponseEntry] = []
        seen: set[str] = set()
        results = merged.get("结果") or ()
        for result in results:
            if not isinstance(result, Mapping):
                continue
            source = context.fighter_by_id(str(result.get("来源") or ""))
            target = context.fighter_by_id(str(result.get("目标") or ""))
            if source is None or target is None:
                continue
            facts = dict(result.get("结果") or {})
            facts.setdefault("行动者", source.id)
            amount = float(facts.get("实际伤害") or facts.get("实际数值") or 0.0)
            tags = tuple(str(value) for value in facts.get("事件标签") or ())
            for kind in result.get("事件类型") or ():
                frame = EventFrame(str(kind), source, target, facts, set(tags))
                parties = {"来源": source, "承受者": target, "行动者": source}
                for raw in self._compiled_listeners(context).get(str(kind), ()):
                    owner = raw[1]
                    if not owner.alive:
                        continue
                    node = raw[6]
                    response_id = node.get("响应ID")
                    if (
                        response_id is None
                        or str(node.get("响应方式") or "结果窗口") != "结果窗口"
                    ):
                        continue
                    if not self._listener_relation_matches(owner, node, parties):
                        continue
                    activation = raw[13]
                    if activation in seen:
                        continue
                    conditions = raw[8]
                    if conditions and not self._conditions_allow(
                        context,
                        owner,
                        target,
                        conditions,
                        amount,
                        facts,
                        tags,
                    ):
                        continue
                    chain_limit = int(raw[15] if len(raw) > 15 else 1)
                    if (
                        chain_limit
                        and context.response_chain_counts.get(activation, 0)
                        >= chain_limit
                    ):
                        continue
                    source_limit = int(raw[17] if len(raw) > 17 else 0)
                    source_key = (activation, source.id)
                    if (
                        source_limit
                        and context.response_chain_source_counts.get(source_key, 0)
                        >= source_limit
                    ):
                        continue
                    per_action = raw[9]
                    per_battle = raw[10]
                    if (
                        per_action
                        and context.trigger_counts.get(activation, 0) >= per_action
                    ):
                        continue
                    if (
                        per_battle
                        and context.battle_trigger_counts.get(activation, 0)
                        >= per_battle
                    ):
                        continue
                    response_id = int(response_id)
                    if not 1 <= response_id <= 99999:
                        continue
                    if not context.consume_response_budget():
                        continue
                    seen.add(activation)
                    context.response_chain_counts[activation] = (
                        context.response_chain_counts.get(activation, 0) + 1
                    )
                    if source_limit:
                        context.response_chain_source_counts[source_key] = (
                            context.response_chain_source_counts.get(source_key, 0) + 1
                        )
                    context.trigger_counts[activation] = (
                        context.trigger_counts.get(activation, 0) + 1
                    )
                    context.battle_trigger_counts[activation] = (
                        context.battle_trigger_counts.get(activation, 0) + 1
                    )
                    effects = raw[11]
                    source_ability = raw[4]
                    build_instance = raw[5]
                    composition = raw[7]

                    def resolve(
                        *,
                        owner=owner,
                        effects=effects,
                        target=target,
                        facts=facts,
                        amount=amount,
                        tags=tags,
                        activation=activation,
                        source_ability=source_ability,
                        build_instance=build_instance,
                        composition=composition,
                    ) -> None:
                        previous_ability = context.current_ability
                        previous_instance = context.current_build_instance
                        previous_composition = context.current_element_composition
                        previous_response_id = context.current_response_id
                        previous_response_entry = context.current_response_entry
                        context.current_response_id = response_id
                        context.current_response_entry = (
                            f"{activation}:{kind}:{response_id}"
                        )
                        context.current_ability = source_ability
                        context.current_build_instance = build_instance
                        context.current_element_composition = dict(composition)
                        context.trigger_stack.add(activation)
                        try:
                            state = context.current_chain_state or facts
                            self._run_effects(
                                context,
                                owner,
                                self._state_target(context, state, target),
                                effects,
                                1.0,
                                event_amount=amount,
                                event_values=state,
                                tags=tags,
                            )
                        finally:
                            context.trigger_stack.discard(activation)
                            context.current_ability = previous_ability
                            context.current_build_instance = previous_instance
                            context.current_element_composition = previous_composition
                            context.current_response_id = previous_response_id
                            context.current_response_entry = previous_response_entry

                    entry = ResponseEntry(
                        entry_id=f"{activation}:{kind}:{response_id}",
                        owner_id=owner.id,
                        response_id=response_id,
                        name=str(node.get("名称") or kind),
                        seals_chain=bool(node.get("封链"))
                        or (
                            str(node.get("极") or "普通") == "极"
                            and len(raw) > 18
                            and str(raw[18]) == "真意"
                        ),
                        available=lambda: self._result_entry_available(
                            context,
                            owner,
                            source,
                            target,
                            node,
                            conditions,
                            facts,
                            amount,
                            tags,
                        ),
                        resolve=resolve,
                    )
                    if (
                        str(node.get("极") or "普通") == "极"
                        and len(raw) > 18
                        and str(raw[18]) == "功法"
                    ):
                        context.pending_extreme_responses.append(
                            (owner.id, entry.resolve)
                        )
                    else:
                        entries.append(entry)
        return tuple(entries)

    def _drain_result_windows(self, context: BattleContext) -> None:
        """消费合并结果事件；未接线时丢弃，避免结果堆积。"""

        if context.suppress_result_windows:
            context.pending_results.clear()
            return
        if context.result_drain_depth:
            return
        provider = self._response_provider
        if provider is None:
            context.pending_results.clear()
            return
        context.result_drain_depth = 1
        try:
            processed = 0
            while context.pending_results and processed < MAX_CHAIN_LINKS:
                merged = context.pending_results.pop(0)
                context.response_chain_counts.clear()
                context.response_chain_source_counts.clear()
                entries = tuple(provider.entries_for(context, merged))
                if not entries:
                    continue
                root_id = self._new_chain_root(context)
                chain = ResponseChain(context.rng, root_id=root_id, window="结果")
                self._register_chain(context, chain)
                ordered_entries = ResponseWindow(context.rng).order(entries)
                previous_order = context.current_response_order
                context.current_response_order = ",".join(
                    entry.entry_id for entry in ordered_entries
                )
                for entry in ordered_entries:
                    if not chain.activate(entry, state=merged):
                        break
                previous_chain = context.current_chain
                previous_state = context.current_chain_state
                previous_window = context.current_chain_window
                context.current_chain = chain
                context.current_chain_window = "结果"
                try:
                    chain.resolve(
                        before_link=lambda link: self._bind_chain_state(context, link),
                        on_skip=lambda link: self._record_response_skip(context, link),
                    )
                finally:
                    context.current_chain = previous_chain
                    context.current_chain_state = previous_state
                    context.current_chain_window = previous_window
                    context.current_response_order = previous_order
                processed += 1
            if context.pending_results:
                context.pending_results.clear()
        finally:
            context.result_drain_depth = 0

    def _formation_active(
        self, context: BattleContext, formation: RuntimeFormation
    ) -> bool:
        """阵基未崩，且主人单位（玩家+道侣）至少一人存活。"""

        if not formation.active:
            return False
        owner = formation.definition.owner_group
        if not owner:
            return True
        members = [
            value
            for value in context.fighters
            if value.combat_group_id == owner and value.group_role == "主战者"
        ]
        return bool(members) and any(value.alive for value in members)

    def _rotate_formations(self, context: BattleContext) -> None:
        """到期的阵法各轮转一次：定目标、摊算冲击、结算、播报。"""

        active = [
            value
            for value in context.formations
            if self._formation_active(context, value)
        ]
        due = [
            value for value in active if context.action_number >= value.next_rotation
        ]
        if not due:
            return
        node_rules = self.catalog.formation_rules
        prepared = self._prepare_rotations(context, active, due, node_rules)
        formation_damage, fighter_damage, impact_events = (
            self._aggregate_rotation_impacts(context, prepared, node_rules)
        )
        collapsed, formation_absorbed, health_changes = self._apply_rotation_damage(
            context, active, formation_damage, fighter_damage
        )
        self._announce_rotation_impacts(
            context, active, impact_events, formation_absorbed, health_changes
        )
        self._announce_formation_collapses(context, collapsed)

    def _formation_detection_multiplier(
        self, context: BattleContext, formation: RuntimeFormation
    ) -> tuple[float, dict[str, Any]]:
        """按阵法检测字段计算本轮冲击倍率；没有检测数据就是 1。"""

        detection = formation.definition.detection
        if detection is None:
            return 1.0, {}
        side = formation.side
        if formation.definition.owner_group:
            owners = [
                value
                for value in context.fighters
                if value.combat_group_id == formation.definition.owner_group
                and value.group_role == "主战者"
            ]
            own_team = tuple(owners) or (
                context.left_team if side == 0 else context.right_team
            )
            source = next(
                (value for value in own_team if value.alive),
                own_team[0] if own_team else context.left,
            )
        else:
            own_team = context.left_team if side == 0 else context.right_team
            source = context.left if side == 0 else context.right
        enemy_team = context.right_team if side == 0 else context.left_team
        own_alive = [value for value in own_team if value.alive]
        enemy_alive = [value for value in enemy_team if value.alive]
        field = detection.field
        health_max = max(1.0, float(source.value("血气上限", source.health)))
        spirit_max = max(1.0, float(source.value("精神上限", source.spirit)))
        if field == "已损失血气":
            value = max(0.0, (health_max - source.health) / health_max * 100)
        elif field == "已损失精神":
            value = max(0.0, (spirit_max - source.spirit) / spirit_max * 100)
        elif field == "护盾比例":
            shield_max = max(1.0, float(source.shield_max))
            value = max(0.0, source.shield / shield_max * 100)
        elif field == "行动条进度":
            value = max(0.0, context.action_progress.get(source.id, 0.0) * 100)
        elif field in ("负面状态层数", "正面状态层数"):
            category = "负面" if field == "负面状态层数" else "正面"
            value = sum(
                max(1, int(status.stacks))
                for status in source.statuses
                if status.category == category
            )
        elif field == "冷却中技能":
            value = sum(1 for turns in source.cooldowns.values() if turns > 0)
        elif field == "敌我存活人数差":
            value = max(0, len(enemy_alive) - len(own_alive))
        elif field == "阵核剩余承载比例":
            capacity = max(1.0, formation.definition.capacity)
            value = max(0.0, formation.remaining_capacity / capacity * 100)
        elif field == "本场击杀数":
            sides = {fighter.id: fighter.side for fighter in context.fighters}
            value = sum(
                1
                for event in context.events
                if event.kind == "死亡后"
                and sides.get(event.source_id) == side
                and sides.get(event.target_combatant_id) not in (None, side)
            )
        elif field == "本场死亡数":
            value = sum(1 for value in own_team if not value.alive)
        elif field == "当前回合数":
            # 一次主行动就是一个回合；这里返回全场回合/行动序号。
            value = max(1, context.action_number)
        elif field == "当前形态":
            value = 1 if source.form != "本相" else 0
        elif field == "双方等级差":
            enemy_level = max(
                (value.level for value in enemy_team), default=source.level
            )
            value = max(0, source.level - enemy_level)
        elif field == "本场触发次数":
            value = sum(context.battle_trigger_counts.values())
        elif field == "目标已损失血气":
            ratios = []
            for target in enemy_team:
                target_max = max(1.0, float(target.value("血气上限", target.health)))
                ratios.append(max(0.0, (target_max - target.health) / target_max * 100))
            value = max(ratios, default=0.0)
        else:
            return 1.0, {}
        match = re.search(
            r"每(?:损失|有|多|过|触发|剩)?\s*(\d+(?:\.\d+)?)", detection.relation
        )
        step = float(match.group(1)) if match else 1.0
        units = max(0.0, float(value)) / max(1.0, step)
        multiplier = 1.0 + float(detection.coefficient) * units
        return multiplier, {
            "检测字段": detection.field,
            "检测关系": detection.relation,
            "检测值": round(float(value), 3),
            "检测单位": round(units, 3),
            "检测倍率": round(multiplier, 4),
            "检测难度": detection.difficulty,
        }

    def _prepare_rotations(
        self,
        context: BattleContext,
        active: list[RuntimeFormation],
        due: list[RuntimeFormation],
        node_rules: Any,
    ) -> list[tuple[RuntimeFormation, float, tuple[Fighter | RuntimeFormation, ...]]]:
        """给每个到期阵法定下本轮的冲击强度与目标，并播报轮转。

        `next_rotation` 与 `rotations` 在**选目标之前**就推进：没有目标的阵法同样
        算轮转过一次，只是不播报、不结算。这是原有语义，别把次序调过来。
        """

        prepared: list[
            tuple[RuntimeFormation, float, tuple[Fighter | RuntimeFormation, ...]]
        ] = []
        for formation in sorted(
            due,
            key=lambda value: (
                value.definition.side,
                value.definition.position,
                value.definition.formation_id,
            ),
        ):
            interval = max(
                1,
                math.ceil(
                    self._formation_base_cycle()
                    / max(1.0, formation.definition.transmission)
                ),
            )
            formation.next_rotation = context.action_number + interval
            formation.rotations += 1
            layers = min(
                formation.rotations,
                max(0, formation.definition.max_rotation_layers),
            )
            growth = 1.0 + formation.definition.rotation_growth * layers / 100.0
            detection_multiplier, detection_values = (
                self._formation_detection_multiplier(context, formation)
            )
            impact = (
                formation.definition.impact * growth * detection_multiplier
            )
            targets = self._rotation_targets(context, formation, active, node_rules)
            if targets is None:
                continue
            prepared.append((formation, impact, targets))
            context.event(
                "阵法轮转后",
                context.left if formation.side == 0 else context.right,
                context.right if formation.side == 0 else context.left,
                f"{formation .definition .name }完成第{formation .rotations }次轮转",
                values={
                    "阵法编号": formation.definition.instance_id
                    or formation.definition.formation_id,
                    "阵法模板": formation.definition.formation_id,
                    "阵法名称": formation.definition.name,
                    "方位": formation.definition.position,
                    "主人": formation.definition.owner_group,
                    "轮转次数": formation.rotations,
                    "轮转层数": layers,
                    "轮转成长": round(growth, 4),
                    **detection_values,
                },
            )
        return prepared

    def _fighter_target_order(
        self,
        context: BattleContext,
        formation: RuntimeFormation,
        enemies: list[Fighter],
    ) -> list[Fighter]:
        """按阵法目标策略给存活修士排目标顺序。"""

        policy = formation.target_policy or context.rng.choice(
            FORMATION_TARGET_POLICIES
        )
        if policy == "残血":
            return sorted(enemies, key=lambda value: min(value.health, value.soul))
        if policy == "最高攻击":
            return sorted(
                enemies,
                key=lambda value: value.value("攻击"),
                reverse=True,
            )
        if policy == "最高速度":
            return sorted(
                enemies,
                key=lambda value: value.value("速度"),
                reverse=True,
            )
        if policy == "最低防御":
            return sorted(enemies, key=lambda value: value.value("防御"))
        if policy == "前排":
            return list(enemies)
        raise ValueError(f"未知阵法目标策略：{policy }")

    def _rotation_targets(
        self,
        context: BattleContext,
        formation: RuntimeFormation,
        active: list[RuntimeFormation],
        node_rules: Any,
    ) -> tuple[Fighter | RuntimeFormation, ...] | None:
        """本轮冲击的候选目标：敌方阵基优先，随后是策略排序的修士。"""

        enemy_formations = [
            value
            for value in active
            if value.side != formation.side and self._formation_active(context, value)
        ]
        enemies = context.right_team if formation.side == 0 else context.left_team
        alive = [value for value in enemies if value.alive and value.counts_for_victory]
        fighters = self._fighter_target_order(context, formation, alive)
        if node_rules.enemy_formation_first and enemy_formations:
            formations = sorted(
                enemy_formations,
                key=lambda value: (
                    value.definition.position,
                    value.definition.instance_id or value.definition.formation_id,
                ),
            )
            return tuple(formations) + tuple(fighters)
        if not fighters:
            return None
        return tuple(fighters)

    def _aggregate_rotation_impacts(
        self,
        context: BattleContext,
        prepared: list[
            tuple[RuntimeFormation, float, tuple[Fighter | RuntimeFormation, ...]]
        ],
        node_rules: Any,
    ) -> tuple[
        dict[int, float],
        dict[str, float],
        list[tuple[Fighter, Fighter, float, Mapping[str, Any]]],
    ]:
        """把冲击按目标顺序摊开；阵基优先，溢出连续传递。"""

        formation_damage: dict[int, float] = {}
        fighter_damage: dict[str, float] = {}
        impact_events: list[tuple[Fighter, Fighter, float, Mapping[str, Any]]] = []
        remaining = {
            id(value): max(0.0, value.remaining_capacity) for value in context.formations
        }
        fighter_state = {
            value.id: (value.health, value.soul) for value in context.fighters
        }
        for formation, impact, targets in prepared:
            if not targets:
                continue
            primary_count = (
                1
                if isinstance(targets[0], RuntimeFormation)
                else min(len(targets), max(1, formation.definition.nodes))
            )
            share = impact / primary_count
            carry = 0.0
            for index, target in enumerate(targets):
                amount = share + carry if index < primary_count else carry
                if amount <= 0:
                    continue
                if isinstance(target, RuntimeFormation):
                    capacity = remaining.get(id(target), 0.0)
                    take = min(amount, capacity)
                    remaining[id(target)] = max(0.0, capacity - take)
                    if take > 0:
                        formation_damage[id(target)] = (
                            formation_damage.get(id(target), 0.0) + take
                        )
                else:
                    health, soul = fighter_state[target.id]
                    capacity = min(health, soul)
                    take = min(amount, capacity)
                    if take > 0:
                        fighter_damage[target.id] = (
                            fighter_damage.get(target.id, 0.0) + take
                        )
                        fighter_state[target.id] = (health - take, soul - take)
                carry = amount - take
                if take <= 0:
                    continue
                source = context.left if formation.side == 0 else context.right
                target_fighter = (
                    context.left
                    if isinstance(target, RuntimeFormation) and target.side == 0
                    else (
                        context.right
                        if isinstance(target, RuntimeFormation)
                        else target
                    )
                )
                impact_events.append(
                    (
                        source,
                        target_fighter,
                        take,
                        {
                            "阵法编号": formation.definition.instance_id
                            or formation.definition.formation_id,
                            "阵法模板": formation.definition.formation_id,
                            "阵法名称": formation.definition.name,
                            "方位": formation.definition.position,
                            "主人": formation.definition.owner_group,
                            "冲击目标": (
                                (
                                    target.definition.instance_id
                                    or target.definition.formation_id
                                )
                                if isinstance(target, RuntimeFormation)
                                else target.id
                            ),
                            "覆盖目标数": len(targets),
                            "冲击数值": take,
                            "是否命中阵法": isinstance(target, RuntimeFormation),
                        },
                    )
                )
        return formation_damage, fighter_damage, impact_events

    def _apply_rotation_damage(
        self,
        context: BattleContext,
        active: list[RuntimeFormation],
        formation_damage: dict[int, float],
        fighter_damage: dict[str, float],
    ) -> tuple[
        list[RuntimeFormation],
        dict[int, float],
        dict[str, tuple[float, float, float, float]],
    ]:
        """先扣阵基承载力，再同时扣修士气血与神魂；阵基归零即崩解。

        返回（崩解清单、阵基实收、各修士四值）：四值是
        气血前/气血后/神魂前/神魂后。阵法冲击是链外触发，结果仍进结果窗口。
        """

        context.begin_result_batch(f"阵法冲击:{context.action_number}")
        collapsed: list[RuntimeFormation] = []
        formation_absorbed: dict[int, float] = {}
        for formation in active:
            damage = formation_damage.get(id(formation), 0.0)
            if damage <= 0:
                continue
            formation_absorbed[id(formation)] = min(
                formation.remaining_capacity, damage
            )
            formation.remaining_capacity = max(
                0.0, formation.remaining_capacity - damage
            )
            if formation.remaining_capacity <= 0 and not formation.collapsed:
                formation.collapsed = True
                collapsed.append(formation)
        fighter_health_changes: dict[str, tuple[float, float, float, float]] = {}
        for fighter in context.fighters:
            damage = fighter_damage.get(fighter.id, 0.0)
            if damage > 0 and fighter.alive:
                health_before = fighter.health
                soul_before = fighter.soul
                was_alive = fighter.alive
                fighter.health = max(0.0, fighter.health - damage)
                fighter.soul = max(0.0, fighter.soul - damage)
                fighter_health_changes[fighter.id] = (
                    health_before,
                    fighter.health,
                    soul_before,
                    fighter.soul,
                )
                impact_source = context.left if fighter.side == 1 else context.right
                context.record_atom_result(
                    {
                        "能力": "阵法冲击",
                        "执行器": "阵法冲击",
                        "来源": impact_source.id,
                        "目标": fighter.id,
                        "事件类型": ("受到伤害后",),
                        "结果": {
                            "实际伤害": damage,
                            "气血前": health_before,
                            "气血后": fighter.health,
                            "神魂前": soul_before,
                            "神魂后": fighter.soul,
                            "事件来源": impact_source.id,
                            "承受者": fighter.id,
                            "行动者": impact_source.id,
                        },
                    }
                )
                if was_alive and not fighter.alive:
                    fighter.spirit = 0
                    source = context.left if fighter.side == 1 else context.right
                    values = {
                        "实际数值": damage,
                        "伤害形式": "阵法冲击",
                        "气血前": health_before,
                        "气血后": fighter.health,
                        "神魂前": soul_before,
                        "神魂后": fighter.soul,
                    }
                    self._dispatch_event(
                        context,
                        kind="死亡后",
                        source=source,
                        target=fighter,
                        amount=damage,
                        values=values,
                        tags=("阵法", "宏观冲击"),
                    )
                    self._dispatch_event(
                        context,
                        kind="击杀后",
                        source=source,
                        target=fighter,
                        amount=damage,
                        values=values,
                        tags=("阵法", "宏观冲击"),
                    )
                    self._remove_source_lifetimes(context, fighter)
        merged = context.end_result_batch()
        if merged is not None:
            context.pending_results.append(merged)
        return collapsed, formation_absorbed, fighter_health_changes

    def _announce_rotation_impacts(
        self,
        context: BattleContext,
        active: list[RuntimeFormation],
        impact_events: list[tuple[Fighter, Fighter, float, Mapping[str, Any]]],
        formation_absorbed: dict[int, float],
        fighter_health_changes: dict[str, tuple[float, float, float, float]],
    ) -> None:
        """播报每次冲击：数值取**实际**发生的那一份（阵基实收或血气差）。"""

        for source, target, impact, values in impact_events:
            event_values = dict(values)
            if bool(event_values["是否命中阵法"]):
                target_formation = next(
                    (
                        value
                        for value in active
                        if (
                            value.definition.instance_id
                            or value.definition.formation_id
                        )
                        == event_values["冲击目标"]
                    ),
                    None,
                )
                event_values["实际数值"] = (
                    formation_absorbed.get(id(target_formation), impact)
                    if target_formation is not None
                    else impact
                )
            else:
                health_before, health_after, soul_before, soul_after = (
                    fighter_health_changes.get(
                        target.id,
                        (
                            target.health,
                            target.health,
                            target.soul,
                            target.soul,
                        ),
                    )
                )
                event_values.update(
                    {
                        "实际数值": health_before - health_after,
                        "伤害前血气": health_before,
                        "伤害后血气": health_after,
                        "伤害前神魂": soul_before,
                        "伤害后神魂": soul_after,
                    }
                )
            context.event(
                "阵法冲击后",
                source,
                target,
                f"{event_values ['阵法名称']}完成宏观冲击",
                impact,
                values=event_values,
                tags=("阵法", "宏观冲击"),
            )

    def _announce_formation_collapses(
        self, context: BattleContext, collapsed: list[RuntimeFormation]
    ) -> None:
        """播报阵基崩解。"""

        for formation in collapsed:
            context.event(
                "阵法崩解后",
                context.left if formation.side == 0 else context.right,
                context.right if formation.side == 0 else context.left,
                f"{formation .definition .name }阵基崩解",
                values={
                    "阵法编号": formation.definition.instance_id
                    or formation.definition.formation_id,
                    "阵法模板": formation.definition.formation_id,
                    "阵法名称": formation.definition.name,
                    "方位": formation.definition.position,
                    "主人": formation.definition.owner_group,
                    "原因": "阵基承载归零",
                    "累计轮转": formation.rotations,
                },
            )

    def _priority_target(
        self, context: BattleContext, actor: Fighter, default_target: Fighter
    ) -> Fighter:
        priority = actor.target_priority
        if priority is None:
            return default_target
        candidates = [
            fighter
            for fighter in context.fighters
            if fighter.alive and fighter.side != actor.side
        ]
        if not candidates:
            return default_target
        return (
            max(candidates, key=priority.key)
            if priority.descending
            else min(candidates, key=priority.key)
        )

    def _decide_action(
        self, context: BattleContext, actor: Fighter, default_target: Fighter
    ) -> ActionIntent:
        preferred = self._priority_target(context, actor, default_target)
        for rule in sorted(
            actor.tactic, key=lambda value: int(value.get("优先级", 0)), reverse=True
        ):
            if not self._conditions_allow(
                context, actor, default_target, rule.get("条件") or (), 0, {}, ()
            ):
                continue
            targets = self._select_targets(
                context,
                actor,
                preferred if rule.get("目标") is None else default_target,
                rule.get("目标"),
            ) or [preferred]
            skills = self._select_skills(context, actor, rule.get("技能"))
            action = str(rule.get("行动") or ("技能" if skills else "普通攻击"))
            return ActionIntent(
                actor.id, action, targets[0].id, skills[0] if skills else ""
            )
        skill = self._next_skill_from_cursor(actor)
        fallback = str(self.catalog.action_rules["主动技能轮转"]["游标"]["无可用行动"])
        return ActionIntent(
            actor.id,
            "技能" if skill else fallback,
            preferred.id,
            skill.key if skill else "",
        )

    def _next_skill_from_cursor(self, actor: Fighter) -> Skill | None:
        if not actor.skills:
            return None
        start = actor.skill_cursor % len(actor.skills)
        for offset in range(len(actor.skills)):
            skill = actor.skills[(start + offset) % len(actor.skills)]
            if not skill.polling:
                continue
            if self._skill_available(
                actor, skill
            ) and actor.spirit >= self._skill_spirit_cost(actor, skill):
                return skill
        return None

    def _advance_skill_cursor(self, actor: Fighter, skill: Skill) -> None:
        if not actor.skills:
            actor.skill_cursor = 0
            return
        index = next(
            (
                index
                for index, candidate in enumerate(actor.skills)
                if candidate.key == skill.key
            ),
            None,
        )
        if index is not None:
            offset = int(
                self.catalog.action_rules["主动技能轮转"]["游标"]["成功后偏移"]
            )
            actor.skill_cursor = (index + offset) % len(actor.skills)

    def _build_fighter(self, snapshot: RuntimeCombatantSnapshot) -> Fighter:
        attributes = self._normalize_attributes(snapshot.attributes)
        derived = _core_derivation(
            snapshot.attack_ratio, snapshot.soul_ratio
        ).apply({"力量": attributes.get("力量", 0.0)})
        attributes["攻击"] = derived.get("攻击", 0.0)
        attributes["神识"] = derived.get("神识", 0.0)
        skills, passives, overflow_rules = self._technique_rules(
            list(snapshot.techniques), attributes
        )
        attributes = self._normalize_attributes(attributes)
        self._apply_percentage_bonuses(
            attributes,
            snapshot.growth_base,
            snapshot.growth_percentages,
            self._collect_percentage_bonuses(snapshot.techniques),
        )
        derivation_base = dict(attributes)
        derivation_rules = (
            *_core_rules(snapshot.attack_ratio, snapshot.soul_ratio),
            *overflow_rules,
        )
        fixed_damage_rules = self._collect_fixed_damage_rules(snapshot.techniques)
        ignore_shield = self._has_fixed_break(snapshot.techniques)
        if (
            self._bloodline is not None
            and snapshot.dna
            and not snapshot.bloodline_disabled
        ):
            bloodline_fixed = self._bloodline.bloodline_fixed(snapshot.dna)
            bloodline_percentages = self._bloodline.bloodline_percentages(snapshot.dna)
            bloodline_awaken_percentages = self._bloodline.bloodline_percentages(
                snapshot.dna, awakenable=True
            )
        else:
            bloodline_fixed = {}
            bloodline_percentages = {}
            bloodline_awaken_percentages = {}
        target_priority = self._collect_target_priority(snapshot.techniques)
        health_max = max(1.0, attributes.get("血气上限", 1))
        spirit_max = max(0.0, attributes.get("精神上限", 0))
        soul_max = max(1.0, attributes.get("神魂上限", 0))
        fighter = Fighter(
            id=str(snapshot.id),
            name=str(snapshot.name or "无名参战者"),
            attributes=attributes,
            limits=self._effective_limits,
            health=self._clamp(
                health_max if snapshot.health is None else snapshot.health,
                0,
                health_max,
            ),
            spirit=self._clamp(
                spirit_max if snapshot.spirit is None else snapshot.spirit,
                0,
                spirit_max,
            ),
            soul=self._clamp(
                soul_max if snapshot.soul is None else snapshot.soul,
                0,
                soul_max,
            ),
            shield=self._clamp(
                snapshot.shield,
                0,
                max(0.0, health_max * attributes.get("护盾上限", 0) / 100.0),
            ),
            statuses=[StatusState.from_dict(value) for value in snapshot.statuses],
            injuries=[
                RuntimeInjury(
                    name=str(value.get("名称") or ""),
                    category=str(value.get("类别") or "负面"),
                    duration_unit=str(value.get("持续单位") or "整场战斗"),
                    remaining_actions=int(value.get("剩余行动") or 0),
                    modifiers={
                        str(key): float(amount)
                        for key, amount in dict(value.get("属性") or {}).items()
                    },
                    action_limits=tuple(
                        str(item) for item in value.get("行动限制") or ()
                    ),
                    source=str(value.get("来源") or ""),
                    source_name=str(value.get("来源名称") or ""),
                    metadata=tuple(value.get("记录") or ()),
                    stacks=max(1, int(value.get("层数") or 1)),
                    max_stacks=max(1, int(value.get("层数上限") or 1)),
                )
                for value in snapshot.injuries
            ],
            bingshi=(
                RuntimeBingshi(
                    counter_name=str(snapshot.bingshi.get("计量") or ""),
                    tier=int(snapshot.bingshi.get("阶") or 0),
                    max_tier=max(1, int(snapshot.bingshi.get("上限") or 9)),
                    baseline={
                        str(key): float(value)
                        for key, value in dict(
                            snapshot.bingshi.get("基准") or {}
                        ).items()
                    },
                    per_tier={
                        str(key): (float(step), str(owner))
                        for key, step, owner in snapshot.bingshi.get("每阶") or ()
                    },
                )
                if snapshot.bingshi
                else None
            ),
            skills=list(skills),
            passives=list(passives),
            cooldowns={str(k): max(0, int(v)) for k, v in snapshot.cooldowns.items()},
            inventory={str(k): max(0, int(v)) for k, v in snapshot.inventory.items()},
            inventory_owner_id=str(snapshot.inventory_owner_id),
            auto_medicine=snapshot.auto_medicine,
            medicine_threshold=self._clamp(snapshot.medicine_threshold, 0, 1),
            skill_cursor=max(0, int(snapshot.skill_cursor)),
            level=max(1, int(snapshot.level)),
            combatant_type=str(snapshot.combatant_type or "修士"),
            attack_ratio=float(snapshot.attack_ratio),
            soul_ratio=float(snapshot.soul_ratio),
            gender=str(snapshot.gender or ""),
            owner_id=str(snapshot.owner_id),
            controller_id=str(snapshot.controller_id or snapshot.id),
            combat_group_id=str(snapshot.combat_group_id),
            group_role=str(snapshot.group_role or "主战者"),
            counts_for_victory=bool(snapshot.counts_for_victory),
            form=str(snapshot.form or "本相"),
            forms=copy.deepcopy(dict(snapshot.forms)),
            tags=set(snapshot.tags),
            tactic=copy.deepcopy(list(snapshot.tactic)),
            battle_profile=self._normalize_battle_profile(snapshot.battle_profile),
            dna=str(snapshot.dna or ""),
            bloodline_disabled=bool(snapshot.bloodline_disabled),
            growth_base=copy.deepcopy(dict(snapshot.growth_base or {})),
            growth_amplifier=float(snapshot.growth_amplifier or 1.0),
            five_elements=self._normalize_five_elements(snapshot.five_elements),
            derivation_base=derivation_base,
            derivation_rules=derivation_rules,
            fixed_damage_rules=fixed_damage_rules,
            bloodline_fixed=bloodline_fixed,
            bloodline_percentages=bloodline_percentages,
            bloodline_awaken_percentages=bloodline_awaken_percentages,
            ignore_shield=ignore_shield,
            target_priority=target_priority,
        )
        self._sync_derived_attack(fighter)
        return fighter

    @staticmethod
    def _collect_fixed_damage_rules(
        techniques: tuple[Mapping[str, Any], ...],
    ) -> tuple[FixedDamageRule, ...]:
        rules: list[FixedDamageRule] = []
        for instance in techniques:
            for raw in instance.get("能力") or ():
                if not isinstance(raw, Mapping) or raw.get("能力") != "固定增伤":
                    continue
                threshold = float(raw.get("目标血气至多", 0) or 0)
                minimum = float(raw.get("目标血气至少", 0) or 0)
                shield_value = raw.get("目标有护盾")
                condition = TargetCondition(
                    gender=str(raw.get("目标性别") or ""),
                    status=str(raw.get("目标状态") or ""),
                    status_category=str(raw.get("目标状态类别") or ""),
                    has_shield=(
                        True
                        if shield_value == "是"
                        else False
                        if shield_value == "否"
                        else None
                    ),
                    health_ratio_at_most=threshold if threshold > 0 else None,
                    health_ratio_at_least=minimum if minimum > 0 else None,
                    level_above_source=raw.get("目标等级高于来源") == "是",
                )
                rules.append(
                    FixedDamageRule(condition, float(raw.get("倍率", 1.0)))
                )
        return tuple(rules)

    @staticmethod
    def _collect_percentage_bonuses(
        techniques: tuple[Mapping[str, Any], ...],
    ) -> tuple[tuple[str, float], ...]:
        rows: list[tuple[str, float]] = []
        for instance in techniques:
            for raw in instance.get("能力") or ():
                if isinstance(raw, Mapping) and raw.get("能力") == "百分比加成":
                    rows.append(
                        (
                            str(raw.get("属性") or ""),
                            float(raw.get("百分比", 0.0) or 0.0),
                        )
                    )
        return tuple(rows)

    @staticmethod
    def _apply_percentage_bonuses(
        attributes: dict[str, float],
        growth_base: Mapping[str, float],
        base_percentages: Mapping[str, float],
        bonuses: tuple[tuple[str, float], ...],
    ) -> None:
        for name, percent in bonuses:
            if not name or not percent:
                continue
            if name in {"攻击", "神识"}:
                raise ValueError("攻击/神识是派生属性，不能写百分比加成")
            if name in {"力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御"}:
                total_percent = float(base_percentages.get(name, 0.0)) + (
                    percent / 100.0
                )
                attributes[name] = float(attributes.get(name, 0.0)) + float(
                    growth_base.get(name, 0.0)
                ) * total_percent
            elif name == "速度":
                attributes[name] = float(attributes.get(name, 100.0)) * (
                    1.0 + percent / 100.0
                )
            else:
                attributes[name] = float(attributes.get(name, 0.0)) + percent

    @staticmethod
    def _has_fixed_break(techniques: tuple[Mapping[str, Any], ...]) -> bool:
        with_break = any(
            isinstance(raw, Mapping) and raw.get("能力") == "固定破盾"
            for instance in techniques
            for raw in instance.get("能力") or ()
        )
        return with_break

    @staticmethod
    def _collect_target_priority(
        techniques: tuple[Mapping[str, Any], ...],
    ) -> TargetPriority | None:
        orders = {
            "血气比例从低到高": ("血气比例", False),
            "血气比例从高到低": ("血气比例", True),
            "攻击从高到低": ("攻击", True),
            "防御从高到低": ("防御", True),
            "护盾从高到低": ("护盾", True),
        }
        for instance in techniques:
            for raw in instance.get("能力") or ():
                if isinstance(raw, Mapping) and raw.get("能力") == "固定目标优先":
                    order = orders.get(str(raw.get("排序") or ""))
                    if order is not None:
                        return TargetPriority(order[0], order[1])
        return None

    @staticmethod
    def _fighter_result(fighter: Fighter) -> CombatantResult:
        return CombatantResult(
            id=fighter.id,
            name=fighter.name,
            attributes=dict(fighter.attributes),
            level=fighter.level,
            combatant_type=fighter.combatant_type,
            health=max(0.0, round(fighter.health, 3)),
            spirit=max(0.0, round(fighter.spirit, 3)),
            soul=max(0.0, round(fighter.soul, 3)),
            soul_max=max(0.0, round(fighter.value("神魂上限", 0.0), 3)),
            shield=max(0.0, round(fighter.shield, 3)),
            statuses=tuple(
                BattleEngine._status_result(status)
                for status in fighter.statuses
                if status.remaining_turns > 0 and status.duration_unit != "整场战斗"
            ),
            cooldowns={k: v for k, v in fighter.cooldowns.items() if v > 0},
            inventory={k: v for k, v in fighter.inventory.items() if v > 0},
            consumed_items=dict(fighter.consumed_items),
            inventory_owner_id=fighter.inventory_owner_id,
            skill_cursor=fighter.skill_cursor,
            form=fighter.form,
            owner_id=fighter.owner_id,
            controller_id=fighter.controller_id,
            combat_group_id=fighter.combat_group_id,
            group_role=fighter.group_role,
            counts_for_victory=fighter.counts_for_victory,
            five_elements=dict(fighter.five_elements),
        )

    @staticmethod
    def _normalize_five_elements(value: RuntimeFormation) -> dict[str, float]:
        allowed = {"木", "火", "土", "金", "水"}
        result = {str(key): float(amount) for key, amount in dict(value or {}).items()}
        if set(result) != allowed:
            raise ValueError("参战者五行根性必须完整包含木火土金水")
        if any(amount < 0 or amount > 100 for amount in result.values()):
            raise ValueError("参战者五行根性必须在 0 到 100 之间")
        if abs(sum(result.values()) - 100) > 1e-6:
            raise ValueError("参战者五行根性总和必须为 100")
        return result

    @staticmethod
    def _status_result(status: str) -> StatusResult:
        return StatusResult(
            name=status.name,
            category=status.category,
            remaining_turns=status.remaining_turns,
            source=status.source,
            source_name=status.source_name,
            source_ability=status.source_ability,
            build_instance=status.build_instance,
            modifiers=dict(status.modifiers),
            stacks=status.stacks,
            max_stacks=status.max_stacks,
            duration_unit=status.duration_unit,
            action_limits=tuple(status.action_limits),
            listeners=tuple(copy.deepcopy(status.listeners)),
            values=copy.deepcopy(status.values),
            expire_with_source=status.expire_with_source,
        )

    def _consume_negative_action_delay(self, context: BattleContext) -> None:
        """把负延后（拉条攒出的提前量）先折成行动条进度。"""

        for fighter in context.fighters:
            if not fighter.alive or not fighter.can_act:
                continue
            delay = context.action_delay.get(fighter.id, 0.0)
            if delay >= 0:
                continue
            bonus = min(-delay, 1.0)
            context.action_delay[fighter.id] = delay + bonus
            progress = context.action_progress.get(fighter.id, 0.0) + bonus
            context.action_progress[fighter.id] = min(progress, 1.0)

    def _advance_timeline(self, context: BattleContext, elapsed: float) -> None:
        """所有人按同一段时间推进；正延后先吃掉时间，再推进行动条。"""

        for fighter in context.fighters:
            if not fighter.alive or not fighter.can_act:
                continue
            rate = self._action_efficiency(context, fighter)
            remaining = elapsed
            delay = context.action_delay.get(fighter.id, 0.0)
            if delay > 0:
                spent = min(delay, remaining * rate)
                delay -= spent
                remaining -= spent / rate
                context.action_delay[fighter.id] = delay
            progress = context.action_progress.get(fighter.id, 0.0) + rate * remaining
            context.action_progress[fighter.id] = min(progress, 1.0)

    def _next_actor(self, context: BattleContext) -> Fighter | None:
        """单步调度：只选下一位行动者，行动结束后重新按当前速度算。"""

        self._consume_negative_action_delay(context)
        candidates: list[tuple[float, float, float, int, int, Fighter]] = []
        for fighter in context.fighters:
            if not fighter.alive or not fighter.can_act:
                continue
            rate = self._action_efficiency(context, fighter)
            progress = context.action_progress.get(fighter.id, 0.0)
            delay = context.action_delay.get(fighter.id, 0.0)
            if progress >= 1.0:
                wait = 0.0
            elif delay > 0:
                wait = delay / rate + (1.0 - progress) / rate
            else:
                wait = (1.0 - progress) / rate
            candidates.append(
                (
                    max(0.0, wait),
                    -float(fighter.value("速度", 100)),
                    context.rng.random(),
                    fighter.side,
                    context.fighter_order.get(fighter.id, 0),
                    fighter,
                )
            )
        if not candidates:
            return None
        candidates.sort(key=lambda value: value[:-1])
        actor = candidates[0][-1]
        self._advance_timeline(context, candidates[0][0])
        # 一次行动结束就回到 0：星铁式下一次行动重新按当前速度排队。
        context.action_progress[actor.id] = 0.0
        return actor

    def _action_efficiency(self, context: BattleContext, fighter: Fighter) -> float:
        """行动效率 = 有效速度 ÷ 标准速度（线性，不设上限）。

        速度是多少就出多少次手：速度 100 是 1 倍、300 是 3 倍。上限由属性表的
        `速度.最高值` 兜住，公式里不再有第二个天花板。
        """

        del context
        rules = self.catalog.action_rules
        baseline = max(0.0001, float(rules.get("标准速度", 100)))
        minimum = max(0.0001, float(rules.get("最低有效速度", 25)))
        effective = max(minimum, fighter.value("速度", 100))
        return effective / baseline

    @staticmethod
    def _normalize_battle_profile(
        value: Mapping[str, object] | None,
    ) -> dict[str, object]:
        profile = copy.deepcopy(dict(value or {}))
        allowed = {"同时承受控制上限", "控制持续上限"}
        unknown = set(profile) - allowed
        if unknown:
            raise ValueError(
                "战斗规格存在未知字段："
                + "、".join(sorted(str(item) for item in unknown))
            )
        for field in ("同时承受控制上限", "控制持续上限"):
            if field in profile:
                limit = profile[field]
                if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
                    raise ValueError(f"战斗规格.{field }必须是正整数")
        return profile

    def _technique_rules(
        self, techniques: tuple[Mapping[str, Any], ...], attributes: dict[str, float]
    ) -> tuple[tuple[Skill, ...], tuple[Skill, ...], tuple[DerivationRule, ...]]:
        skills, passives = [], []
        overflow_rules: list[DerivationRule] = []
        for instance in sorted(
            techniques, key=lambda value: int(value.get("出生序号", 0))
        ):
            for index, raw in enumerate(instance.get("能力") or ()):
                node = dict(raw)
                # 这里**故意把 `raw` 而不是 `node`（刚做的副本）交给 `parse_node`**：解析只读
                # `value.get("能力")`（见 `CombatCatalog.parse_node`），而 `node` 是 `raw` 的
                # 逐键副本、`能力` 一字不差，所以两者的 `RuleNode` 与 `executor` 必然相同；
                # 但 `parse_node` 的缓存是**按对象身份**认的（`dict.get(id(value))` + `values is value`），
                # 副本每次都是新对象 ⇒ 永远命不中。实测这一处 3,546 次调用 **零命中**、7.1 ms
                # （单次 ~2 µs，因为每次都要走一遍 `abilities` 查表 + 建 `RuleNode`）；
                # 改交 `raw` 后 `raw`（来自构筑的 `能力` 列表）在一场里身份不变 ⇒ 只剩首见那几次未命中。
                # 后面 `handler(...)` 拿到的仍是那个副本 `node`，可变、可写，语义未动。
                executor = self.catalog.parse_node(raw).executor
                if executor in {"固定增伤", "固定破盾", "固定目标优先", "百分比加成"}:
                    continue
                if executor in {"属性溢出转化", "属性转化"}:
                    source = str(node.get("来源属性") or "")
                    target = str(node.get("目标属性") or "")
                    definition = self.catalog.attributes.get(source) or {}
                    ceiling = (
                        definition.get("最高值")
                        if executor == "属性溢出转化"
                        else None
                    )
                    overflow_rules.append(
                        DerivationRule(
                            f"{executor}:{source}→{target}",
                            source,
                            target,
                            float(node.get("转化比例", 1.0)),
                            100 + len(overflow_rules),
                            True,
                            float(ceiling) if ceiling is not None else None,
                            float(node.get("取整到", 0) or 0),
                        )
                    )
                    continue
                handler = self._assembly_handlers.get(executor)
                if handler is None:
                    raise ValueError(f"战斗核心未实现装配执行器：{executor }")
                handler(instance, index, node, attributes, skills, passives)
        skills.sort(key=self._skill_order_key)
        passives.sort(
            key=lambda value: (
                int(value.get("结算顺序", 1)),
                int(value.get("装配位序", 0)),
                str(value.get("物品编号") or ""),
                int(value.get("能力序号", 0)),
                int(value.get("效果序号", 0)),
            )
        )
        return tuple(skills), tuple(passives), tuple(overflow_rules)

    @staticmethod
    def _assemble_attributes(
        instance: Mapping[str, Any],
        index: int,
        node: Mapping[str, Any],
        attributes: dict[str, float],
        skills: list[Skill],
        passives: list[dict[str, Any]],
    ) -> None:
        del index, skills, passives
        multiplier = float(instance.get("威力倍率", 1))
        for key, value in dict(node.get("属性") or {}).items():
            attributes[str(key)] = (
                attributes.get(str(key), 0) + float(value) * multiplier
            )

    @staticmethod
    def _assemble_fixed_damage(
        instance: Mapping[str, Any],
        index: int,
        node: Mapping[str, Any],
        attributes: dict[str, float],
        skills: list[Skill],
        passives: list[dict[str, Any]],
    ) -> None:
        del instance, index, node, attributes, skills, passives

    def _assemble_overflow(
        self,
        instance: Mapping[str, Any],
        index: int,
        node: Mapping[str, Any],
        attributes: dict[str, float],
        skills: list[Skill],
        passives: list[dict[str, Any]],
    ) -> None:
        """把某项属性**超出最高有效值**的那一截，按比例折成另一项属性。

        `最高值` 是有效上限不是硬上限（见 `_normalize_attributes`）：暴击率堆到 150，
        100 仍然算暴击，多出来的 50 由这条能力换成别的属性——这就是器律的「换一种兑现方式」。
        """

        del index, skills, passives
        source_key = str(node.get("来源属性") or "")
        target_key = str(node.get("目标属性") or "")
        if not source_key or not target_key:
            return
        definition = self.catalog.attributes.get(source_key) or {}
        ceiling = float(definition.get("最高值", math.inf))
        if math.isinf(ceiling):
            return
        overflow = float(attributes.get(source_key, 0)) - ceiling
        if overflow <= 0:
            return
        ratio = float(node.get("转化比例", 1.0))
        step = float(node.get("取整到", 0.1)) or 0.0
        gained = overflow * ratio
        if step:
            gained = round(gained / step) * step
        attributes[target_key] = attributes.get(target_key, 0) + gained

    def _assemble_active_skill(
        self,
        instance: Mapping[str, Any],
        index: int,
        node: Mapping[str, Any],
        attributes: dict[str, float],
        skills: list[Skill],
        passives: list[dict[str, Any]],
    ) -> None:
        del attributes, passives
        source_name = str(instance.get("功法") or instance.get("名称") or "能力")
        source_id = str(instance.get("编号") or source_name)
        skills.append(
            Skill(
                key=f"{instance .get ('实例',source_name )}:{index }",
                name=str(node.get("名称") or source_name),
                born_order=int(instance.get("出生序号", 0)),
                release_order=int(node.get("释放顺序", index + 1)),
                source_id=source_id,
                source_category=str(instance.get("来源类别") or "功法"),
                build_instance=str(instance.get("实例") or ""),
                ability_order=index,
                multiplier=float(instance.get("威力倍率", 1)),
                spirit_cost=max(0.0, float(node.get("精神消耗", 0))),
                cooldown_actions=max(0, int(node.get("冷却行动", 0))),
                response_id=max(0, int(node.get("响应ID", 0) or 0)),
                extreme=str(node.get("极") or "普通") == "极",
                effects=tuple(copy_definition(node.get("效果") or ())),
                tags=tuple(str(value) for value in node.get("标签") or ()),
                costs=tuple(copy_definition(node.get("额外代价") or ())),
                use_limit=max(0, int(node.get("使用次数", 0))),
                cooldown_group=str(node.get("共享冷却") or ""),
                rollback_on_failure=bool(node.get("失败时回滚", False)),
                polling=str(instance.get("功法类型") or "") != "应对",
                element_composition=copy_definition(
                    dict(
                        node.get("属性构成")
                        or instance.get("属性构成")
                        or {"无相": 100}
                    )
                ),
            )
        )

    def _assemble_passive_skill(
        self,
        instance: Mapping[str, Any],
        index: int,
        node: Mapping[str, Any],
        attributes: dict[str, float],
        skills: list[Skill],
        passives: list[dict[str, Any]],
    ) -> None:
        """装配一条被动。"""

        del attributes, skills
        source_name = str(instance.get("功法") or instance.get("名称") or "能力")
        source_id = str(instance.get("编号") or source_name)
        born_order = int(instance.get("出生序号", 0))
        for effect_index, raw in enumerate(node.get("效果") or ()):
            passives.append(
                {
                    "监听键": f"{source_name }:{index }:{effect_index }",
                    "来源能力": str(node.get("名称") or source_name),
                    "结算顺序": int(node.get("结算顺序", 1)),
                    "装配位序": born_order,
                    "物品编号": source_id,
                    "来源类别": str(instance.get("来源类别") or "功法"),
                    "功法类型": str(instance.get("功法类型") or ""),
                    "构筑实例": str(instance.get("实例") or ""),
                    "属性构成": copy_definition(
                        dict(
                            node.get("属性构成")
                            or instance.get("属性构成")
                            or {"无相": 100}
                        )
                    ),
                    "能力序号": index,
                    "效果序号": effect_index,
                    "词条": copy_definition(dict(instance.get("词条") or {})),
                    "节点": copy_definition(dict(raw)),
                }
            )

    def _normalize_attributes(self, values: Mapping[str, float]) -> dict[str, float]:
        result = {}
        for key, definition in self.catalog.attributes.items():
            value = float(values.get(key, definition.get("默认值", 0)))
            minimum = float(definition.get("最低值", -math.inf))
            # `最高值` 是**最高有效值**，不是硬上限：属性允许超出去，超出的那一截
            # 由 `属性溢出转化` 折成别的属性；判定侧各自按有效值截断（暴击率按
            # `min(概率, 1)` 算），所以这里只钳下限。
            unit = max(0.0, float(definition.get("最小单位", 0)))
            value = max(minimum, value)
            if unit:
                value = round(value / unit) * unit
            result[str(key)] = value
        return result

    def _growth_at_action_start(self, context, actor) -> None:
        """等级成长那一份 × 成长放大器（兵势等）。

        属性里**本来就有**「无系数的那一份」（升级时并进去的），所以这里只补**系数带来的增量**：
        那一份 ×（系数 − 1）。血线觉醒在 _sync_derived_attack 里只放大血脉百分比，不再乘这里。
        """

        del context
        applied = actor.growth_applied
        for key in tuple(applied):
            if key in actor.attributes:
                actor.attributes[key] = float(actor.attributes[key]) - float(
                    applied[key]
                )
        applied.clear()
        if not actor.growth_base:
            self._sync_derived_attack(actor)
            return
        factor = float(actor.growth_amplifier or 1.0) - 1.0
        if factor == 0.0:
            return
        for key, value in actor.growth_base.items():
            name = str(key)
            amount = float(value) * factor
            actor.attributes[name] = float(actor.attributes.get(name, 0.0)) + amount
            applied[name] = amount
        self._sync_derived_attack(actor)

    def _sync_derived_attack(self, actor: Fighter) -> None:
        # 先撤掉上一轮血脉加成，再按当前气血/神魂重新取觉醒档。
        for key, value in tuple(actor.bloodline_applied.items()):
            if key in actor.attributes:
                actor.attributes[key] = float(actor.attributes[key]) - float(value)
        actor.bloodline_applied.clear()

        for key, value in actor.bloodline_fixed.items():
            amount = float(value)
            actor.attributes[key] = float(actor.attributes.get(key, 0.0)) + amount
            actor.bloodline_applied[key] = (
                actor.bloodline_applied.get(key, 0.0) + amount
            )

        factor = 1.0
        if (
            actor.bloodline_percentages
            and self._bloodline is not None
            and actor.dna
            and not actor.bloodline_disabled
        ):
            hp_limit = max(1.0, float(actor.value("气血上限", 0.0)))
            soul_limit = max(1.0, float(actor.value("神魂上限", 0.0)))
            factor = float(
                self._bloodline.awaken(
                    actor.dna,
                    float(actor.health) / hp_limit * 100.0,
                    float(actor.soul) / soul_limit * 100.0,
                )
            )

        base_attributes = {
            "力量",
            "气血上限",
            "血气上限",
            "神魂上限",
            "精神上限",
            "防御",
            "速度",
        }
        def add_percentages(
            percentages: Mapping[str, float], scale: float
        ) -> None:
            for key, value in percentages.items():
                if key in base_attributes:
                    amount = (
                        float(actor.growth_base.get(key, 0.0))
                        * scale
                        * (float(value) / 100.0)
                    )
                else:
                    amount = scale * float(value)
                actor.attributes[key] = float(actor.attributes.get(key, 0.0)) + amount
                actor.bloodline_applied[key] = (
                    actor.bloodline_applied.get(key, 0.0) + amount
                )

        # 不能觉醒的血脉百分比恒为 1 倍；能觉醒的再补 (A - 1) 倍。
        add_percentages(actor.bloodline_percentages, 1.0)
        if actor.bloodline_awaken_percentages:
            add_percentages(actor.bloodline_awaken_percentages, factor - 1.0)

        rules = actor.derivation_rules or _core_rules(
            actor.attack_ratio, actor.soul_ratio
        )
        values = dict(actor.derivation_base) or {
            "力量": float(actor.attributes.get("力量", 0.0))
        }
        for key in tuple(values):
            current = actor.value(key)
            stored = float(actor.attributes.get(key, values[key]))
            values[key] = values[key] + (current - stored)
        derived = DerivationPipeline(rules).apply(values)
        targets = {rule.target for rule in rules}
        for key in targets:
            value = derived.get(key, 0.0)
            limit = self._effective_limits.limit(key)
            if limit is not None:
                value = limit.apply(value)
            actor.attributes[key] = value

    def _recover_at_action_start(self, context: BattleContext, actor: Fighter) -> None:
        before = {str(key): float(value) for key, value in actor.attributes.items()}
        context.begin_result_batch(f"血脉成长:{context.action_number}:{actor.id}")
        try:
            self._growth_at_action_start(context, actor)
        finally:
            after = {str(key): float(value) for key, value in actor.attributes.items()}
            changed = {
                key: {"前": before.get(key, 0.0), "后": value}
                for key, value in after.items()
                if before.get(key, 0.0) != value
            }
            if changed:
                context.record_atom_result(
                    {
                        "能力": "血脉成长",
                        "执行器": "行动开始重算",
                        "来源": actor.id,
                        "目标": actor.id,
                        "事件类型": ("行动开始",),
                        "结果": {"属性变化": changed},
                    }
                )
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)

    def _tick_cooldowns(self, context: BattleContext, fighter: Fighter) -> None:
        decrement = int(self.catalog.action_rules["技能冷却"]["推进"]["每次减少"])
        for key in tuple(fighter.cooldowns):
            before = fighter.cooldowns[key]
            after = max(0, before - decrement)
            fighter.cooldowns[key] = after
            skill = self._skill_by_key(fighter, key)
            context.event(
                "技能冷却变化后",
                fighter,
                fighter,
                f"{skill .name if skill else key }冷却推进",
                after - before,
                values={
                    "技能": skill.name if skill else key,
                    "技能键": key,
                    "变化前数值": before,
                    "变化后数值": after,
                },
            )
            if before > 0 and after == 0:
                context.event(
                    "技能冷却完成后",
                    fighter,
                    fighter,
                    f"{skill .name if skill else key }冷却完成",
                    values={"技能": skill.name if skill else key, "技能键": key},
                )

    def _skill_spirit_cost(self, actor: Fighter, skill: Skill) -> float:
        return max(
            0.0, skill.spirit_cost * max(0.0, 1 - self._percent(actor, "精神消耗修正"))
        )

    def _cast_skill(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        skill: Skill,
        *,
        triggered: bool = False,
        ignore_cost: bool = False,
        ignore_cooldown: bool = False,
        multiplier: float = 1.0,
        pre_paid: bool = False,
        pre_snapshot: object | None = None,
        paid_spirit_cost: float | None = None,
    ) -> bool:
        """施放一门技能：过闸、付代价、跑效果、落冷却；任一步失败都按原因播报。"""

        if (
            skill is None
            or skill.disabled
            or (skill.use_limit and skill.uses >= skill.use_limit)
        ):
            return False
        spirit_cost = (
            float(paid_spirit_cost)
            if paid_spirit_cost is not None
            else self._skill_spirit_cost(actor, skill)
        )
        if self._skill_cast_refused(
            context,
            actor,
            target,
            skill,
            spirit_cost,
            ignore_cost=ignore_cost or pre_paid,
            ignore_cooldown=ignore_cooldown,
        ):
            return False
        frame = self._announce_skill_cast(
            context,
            actor,
            target,
            skill,
            spirit_cost,
            triggered=triggered,
            kind="技能施放前",
        )
        if frame.cancelled:
            self._skill_cast_failed(
                context, actor, target, skill, "被取消", tags=skill.tags
            )
            return False
        target = frame.target
        # 没有代价且失败不回滚时，没有任何分支会读取事务快照。
        # 触发技忽略代价的情况也相同；其余情况仍在付代价前保存全场。
        snapshot = (
            pre_snapshot
            if pre_paid
            else (
                self._transaction_snapshot(context)
                if skill.rollback_on_failure
                or (not ignore_cost and (spirit_cost > 0 or skill.costs))
                else None
            )
        )
        if not pre_paid and not self._pay_skill_costs(
            context,
            actor,
            target,
            skill,
            spirit_cost,
            snapshot,
            ignore_cost=ignore_cost,
        ):
            return False
        success = self._run_skill_effects(context, actor, target, skill, multiplier)
        if not success and skill.rollback_on_failure:
            self._restore_transaction(context, snapshot)
            self._skill_cast_failed(
                context, actor, target, skill, "技能前置条件未满足", tags=skill.tags
            )
            return False
        cooldown = self._skill_cooldown(actor, skill)
        if not ignore_cooldown:
            self._apply_skill_cooldown(actor, skill, cooldown)
        skill.uses += 1
        self._announce_skill_cast(
            context,
            actor,
            target,
            skill,
            spirit_cost,
            triggered=triggered,
            kind="技能施放后",
        )
        return success

    def _skill_cast_allowed(
        self,
        context: BattleContext,
        actor: Fighter,
        skill: Skill,
        *,
        ignore_cost: bool = False,
        ignore_cooldown: bool = False,
    ) -> bool:
        """无副作用的发动前检查；用于决定是否打开前置响应窗口。"""

        if (
            skill is None
            or skill.disabled
            or (skill.use_limit and skill.uses >= skill.use_limit)
        ):
            return False
        if self._action_restricted(context, actor, "技能"):
            return False
        if not ignore_cooldown and actor.cooldowns.get(skill.key, 0) > 0:
            return False
        if not ignore_cost and actor.spirit < self._skill_spirit_cost(actor, skill):
            return False
        return True

    def _skill_cast_refused(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        skill: Skill,
        spirit_cost: float,
        *,
        ignore_cost: bool,
        ignore_cooldown: bool,
    ) -> bool:
        """过不了闸返回 `True` 并播报原因；冷却未好是**静默**拒绝，不播报。"""

        if self._action_restricted(context, actor, "技能"):
            self._skill_cast_failed(context, actor, target, skill, "行动限制")
            return True
        if not ignore_cooldown and actor.cooldowns.get(skill.key, 0) > 0:
            return True
        if not ignore_cost and actor.spirit < spirit_cost:
            self._skill_cast_failed(context, actor, target, skill, "精神不足")
            return True
        return False

    def _skill_cast_failed(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        skill: Skill,
        reason: str,
        *,
        tags: tuple[str, ...] = (),
    ) -> None:
        """播报一次施放失败。原因写在 values 里，前端按它取文案。"""

        self._dispatch_event(
            context,
            kind="技能施放失败后",
            source=actor,
            target=target,
            values={"技能": skill.name, "技能键": skill.key, "原因": reason},
            tags=tags,
        )

    def _announce_skill_cast(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        skill: Skill,
        spirit_cost: float,
        *,
        triggered: bool,
        kind: str,
    ) -> EventFrame:
        """播报一次施放事件，返回事件帧。「施放前」与「施放后」同构，只有 kind 不同，
        所以载荷只写一份——两处各写一份时，改了一个必忘另一个。
        """

        return self._dispatch_event(
            context,
            kind=kind,
            source=actor,
            target=target,
            values={
                "技能": skill.name,
                "技能键": skill.key,
                "精神消耗": spirit_cost,
                "行动类型": "触发技能" if triggered else "技能",
            },
            tags=skill.tags,
        )

    def _pay_skill_costs(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        skill: Skill,
        spirit_cost: float,
        snapshot: RuntimeCombatantSnapshot,
        *,
        ignore_cost: bool,
    ) -> bool:
        """先付精神、再付额外代价；任一项不足就回滚本次事务并播报。"""

        if ignore_cost:
            return True
        if spirit_cost > 0 and not self._ability_consume_resource(
            context,
            actor,
            actor,
            {
                "目标": {"能力": "选择目标", "范围": "自身"},
                "资源": "精神",
                "数值": spirit_cost,
                "不足时是否失败": True,
            },
            1,
        ):
            self._restore_transaction(context, snapshot)
            return False
        for cost in skill.costs:
            if not self._execute_mechanism(
                context, actor, target, dict(cost), skill.multiplier
            ):
                self._restore_transaction(context, snapshot)
                self._skill_cast_failed(
                    context, actor, target, skill, "额外代价不足", tags=skill.tags
                )
                return False
        return True

    def _run_skill_effects(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        skill: Skill,
        multiplier: float,
    ) -> bool:
        """跑完技能的全部效果，返回是否全部成功。

        期间把「当前能力 / 构筑实例 / 五行构成」换成这门技能的，好让效果里的取值
        读到正确的来源；无论成败都在 `finally` 里还原。
        """

        actor.current_skill = skill.key
        previous_composition = context.current_element_composition
        previous_ability = context.current_ability
        previous_instance = context.current_build_instance
        context.current_ability = skill.name
        context.current_build_instance = skill.build_instance
        context.current_element_composition = dict(skill.element_composition)
        success = True
        try:
            for node in skill.effects:
                success = (
                    self._execute_mechanism(
                        context,
                        actor,
                        target,
                        dict(node),
                        skill.multiplier * multiplier,
                    )
                    and success
                )
        finally:
            actor.current_skill = ""
            context.current_ability = previous_ability
            context.current_build_instance = previous_instance
            context.current_element_composition = previous_composition
        return success

    def _skill_cooldown(self, actor: Fighter, skill: Skill) -> int:
        """这门技能本次要落的冷却行动数（已按冷却缩减与余数处理折算）。"""

        reduction = self._clamp(self._percent(actor, "冷却缩减"), -5, 0.8)
        raw_cooldown = skill.cooldown_actions * (1 - reduction)
        rounding = self.catalog.action_rules["技能冷却"]["余数处理"]
        return max(
            0,
            math.ceil(raw_cooldown) if rounding == "向上取整" else int(raw_cooldown),
        )

    def _apply_skill_cooldown(
        self, actor: Fighter, skill: Skill, cooldown: int
    ) -> None:
        """落冷却；带冷却组的技能会把同组技能一起压到不低于本次冷却。"""

        if not cooldown:
            return
        actor.cooldowns[skill.key] = cooldown
        if skill.cooldown_group:
            for other in actor.skills:
                if other.cooldown_group == skill.cooldown_group:
                    actor.cooldowns[other.key] = max(
                        actor.cooldowns.get(other.key, 0), cooldown
                    )

    def _basic_attack(
        self, context: BattleContext, source: Fighter, target: Fighter
    ) -> bool:
        if self._action_restricted(context, source, "普通攻击"):
            return False
        context.begin_result_batch(
            f"普攻:{context.action_number}:{source.id}:{target.id}"
        )
        try:
            frame = self._dispatch_event(
                context,
                kind="普通攻击前",
                source=source,
                target=target,
                values={"行动类型": "普通攻击"},
                tags=("普通攻击",),
            )
            if frame.cancelled:
                return False
            target = frame.target
            power = max(0.0, self._percent(source, "普通攻击威力"))
            applied = self._deal_attack(
                context, source, target, power, "普通攻击", tags=("普通攻击",)
            )
            self._dispatch_event(
                context,
                kind="普通攻击后",
                source=source,
                target=target,
                amount=applied,
                values={"实际数值": applied, "行动类型": "普通攻击"},
                tags=("普通攻击",),
            )
            if applied > 0:
                context.record_atom_result(
                    {
                        "能力": "普通攻击",
                        "执行器": "普通攻击",
                        "来源": source.id,
                        "目标": target.id,
                        "事件类型": context.atom_event_kinds(),
                        "结果": {
                            "实际伤害": applied,
                            "行动者": source.id,
                            "事件来源": source.id,
                            "承受者": target.id,
                        },
                    }
                )
            return True
        finally:
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)

    def _action_restricted(
        self, context: BattleContext, fighter: Fighter, action: str
    ) -> bool:
        """这条状态限制得住这次行动吗。"""

        for status in fighter.statuses:
            if (
                "行动" not in status.action_limits
                and action not in status.action_limits
            ):
                continue
            return True
        for injury in fighter.injuries:
            if (
                "行动" not in injury.action_limits
                and action not in injury.action_limits
            ):
                continue
            return True
        return False

    def _deal_attack(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        power: float,
        label: str,
        *,
        damage_form: str = "直接",
        defense_rule: str = "普通",
        tags: tuple[str, ...] = (),
        can_miss: bool = True,
        can_critical: bool = True,
        can_block: bool = True,
        allow_followups: bool = True,
        raw_amount: float | None = None,
        can_lifesteal: bool = True,
    ) -> float:
        raw = max(
            0.0,
            (
                float(raw_amount)
                if raw_amount is not None
                else source.value("攻击", 1) * max(0.0, float(power))
            ),
        )
        resolution = self._apply_damage(
            context,
            source,
            target,
            raw,
            label=label,
            damage_form=damage_form,
            defense_rule=defense_rule,
            can_miss=can_miss,
            can_critical=can_critical,
            can_block=can_block,
            tags=tuple(tags),
        )
        if can_lifesteal and source.alive:
            resource = resolution.request.resource
            dealt = (
                resolution.soul_damage
                if resource == "神魂"
                else resolution.health_damage
            )
            if dealt > 0:
                rate = self._percent(
                    source, "神魂吸血率" if resource == "神魂" else "吸血率"
                ) + self._percent(source, "全能吸血率")
                if rate > 0:
                    self._ability_recover_resource(
                        context,
                        source,
                        source,
                        {
                            "目标": {"能力": "选择目标", "范围": "自身"},
                            "资源": resource,
                            "数值": dealt * rate,
                        },
                        1,
                    )
        if (
            allow_followups
            and resolution.actual_damage > 0
            and target.alive
            and self._judgement(
                context, "连击", self._percent(source, "连击率"), who=source
            )
        ):
            self._deal_attack(
                context,
                source,
                target,
                power * self._percent(source, "连击伤害"),
                "连击",
                tags=(*tags, "连击", "派生伤害"),
                allow_followups=False,
            )
        return resolution.actual_damage

    def _apply_damage(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        amount: float,
        *,
        ignore_defense: bool = False,
        label: str = "伤害",
        damage_form: str = "直接",
        defense_rule: str = "普通",
        resource: str = "血气",
        can_miss: bool = False,
        can_critical: bool = True,
        can_block: bool = True,
        tags: tuple[str, ...] = (),
        allow_reactions: bool = True,
        element_facts: dict[str, object] | None = None,
    ) -> DamageResolution:
        effective_rule = (
            "无视防御" if ignore_defense and defense_rule == "普通" else defense_rule
        )
        judgement = self._dispatch_event(
            context,
            kind="命中判定前",
            source=source,
            target=target,
            amount=amount,
            values={"行动类型": damage_form, "伤害名称": label},
            tags=tags,
        )
        tags = tuple(judgement.tags)
        allow_critical = can_critical
        if allow_critical:
            judgement = self._dispatch_event(
                context,
                kind="暴击判定前",
                source=source,
                target=target,
                amount=amount,
                values={
                    "暴击率": self._percent(source, "暴击率"),
                    "行动类型": damage_form,
                },
                tags=tags,
            )
            tags = tuple(judgement.tags)
            allow_critical = not judgement.cancelled
        if can_block and effective_rule != "真实":
            judgement = self._dispatch_event(
                context,
                kind="格挡判定前",
                source=source,
                target=target,
                amount=amount,
                values={
                    "格挡率": self._percent(target, "格挡率"),
                    "行动类型": damage_form,
                },
                tags=tags,
            )
            tags = tuple(judgement.tags)
        resolution = self.damage.resolve(
            DamageRequest(
                amount=max(0.0, float(amount)),
                label=label,
                damage_form=damage_form,
                defense_rule=effective_rule,
                resource=resource,
                tags=tags,
                can_miss=can_miss,
                can_critical=allow_critical,
                can_block=can_block,
            ),
            source=source,
            target=target,
            rng=context.rng,
            judge=lambda kind, chance, roll: self._judgement(
                context, kind, chance, roll, who=source
            ),
        )
        if not resolution.hit:
            self._dispatch_event(
                context,
                kind="闪避后",
                source=source,
                target=target,
                values={**resolution.values(), **(element_facts or {})},
                tags=tags,
            )
            return resolution
        self._dispatch_event(
            context,
            kind="命中后",
            source=source,
            target=target,
            amount=resolution.breakdown.limited,
            values={**resolution.values(), **(element_facts or {})},
            tags=tags,
        )
        pre = self._dispatch_event(
            context,
            kind="造成伤害前",
            source=source,
            target=target,
            amount=resolution.breakdown.limited,
            values={**resolution.values(), "当前数值": resolution.breakdown.limited},
            tags=tags,
        )
        tags = tuple(pre.tags)
        if pre.target is not target:
            target = pre.target
            resolution = self.damage.resolve(
                resolution.request,
                source=source,
                target=target,
                rng=context.rng,
                judge=lambda kind, chance, roll: self._judgement(
                    context, kind, chance, roll
                ),
            )
        target_was_alive = target.alive
        resolution = self.damage.with_limited_damage(
            resolution, 0 if pre.cancelled else pre.amount
        )
        if resolution.defeated:
            fatal = self._dispatch_event(
                context,
                kind="受到致命伤害",
                source=source,
                target=target,
                amount=resolution.actual_damage,
                values=resolution.values(),
                tags=tags,
            )
            if fatal.cancelled:
                keep_key = (
                    "保留神魂" if resolution.request.resource == "神魂" else "保留血气"
                )
                resolution = self.damage.with_minimum_resource(
                    resolution, float(fatal.facts.get(keep_key, 1))
                )
        target.shield = resolution.shield_after
        if resolution.request.resource == "神魂":
            target.soul = resolution.soul_after
        else:
            target.health = resolution.health_after
        values = resolution.values()
        values["伤害名称"] = resolution.request.label
        values["实际数值"] = resolution.actual_damage
        if resolution.critical:
            self._dispatch_event(
                context,
                kind="暴击后",
                source=source,
                target=target,
                amount=resolution.actual_damage,
                values=values,
                tags=tags,
            )
        if resolution.blocked:
            self._dispatch_event(
                context,
                kind="格挡后",
                source=source,
                target=target,
                amount=resolution.actual_damage,
                values=values,
                tags=tags,
            )
        if resolution.shield_damage > 0:
            self._dispatch_event(
                context,
                kind="护盾吸收后",
                source=source,
                target=target,
                amount=resolution.shield_damage,
                values=values,
                tags=tags,
            )
        self._dispatch_event(
            context,
            kind="造成伤害后",
            source=source,
            target=target,
            amount=resolution.actual_damage,
            values=values,
            tags=tags,
        )
        self._dispatch_event(
            context,
            kind="受到伤害后",
            source=source,
            target=target,
            amount=resolution.actual_damage,
            values=values,
            tags=tags,
        )
        self._absorb_field_damage(context, source, target, resolution.actual_damage)
        if resolution.shield_broken:
            self._dispatch_event(
                context,
                kind="护盾破碎后",
                source=source,
                target=target,
                amount=resolution.shield_damage,
                values=values,
                tags=tags,
            )
        if (
            target_was_alive
            and not target.alive
            and target.id not in context.dead_reported
        ):
            context.dead_reported.add(target.id)
            target.spirit = 0
            self._dispatch_event(
                context,
                kind="死亡后",
                source=source,
                target=target,
                amount=resolution.actual_damage,
                values=values,
                tags=tags,
            )
            self._remove_source_lifetimes(context, target)
            if not target.alive:
                self._dispatch_event(
                    context,
                    kind="击杀后",
                    source=source,
                    target=target,
                    amount=resolution.actual_damage,
                    values=values,
                    tags=tags,
                )
        if (
            allow_reactions
            and resolution.actual_damage > 0
            and damage_form == "直接"
            and source is not target
        ):
            reflect = resolution.actual_damage * self._percent(target, "反伤率")
            if reflect > 0 and source.alive:
                self._apply_damage(
                    context,
                    target,
                    source,
                    reflect,
                    label="反伤",
                    damage_form="反伤",
                    defense_rule="真实",
                    resource=resolution.request.resource,
                    can_critical=False,
                    can_block=False,
                    tags=("反伤", "派生伤害"),
                    allow_reactions=False,
                )
            if (
                source.alive
                and target.alive
                and self._judgement(
                    context, "反击", self._percent(target, "反击率"), who=target
                )
            ):
                self._deal_attack(
                    context,
                    target,
                    source,
                    1,
                    "反击",
                    tags=("反击", "派生伤害"),
                    allow_followups=False,
                )
        return resolution

    def _advance_lifecycles(self, context: BattleContext, actor: Fighter) -> None:
        kept_injuries = []
        for injury in actor.injuries:
            if injury.duration_unit == "状态承受者行动":
                injury.remaining_actions -= 1
            if injury.remaining_actions > 0 or injury.duration_unit == "整场战斗":
                kept_injuries.append(injury)
        actor.injuries = kept_injuries
        kept = []
        dropped_with_listeners = False
        for status in actor.statuses:
            if status.duration_unit == "状态承受者行动":
                status.remaining_turns -= 1
            if status.remaining_turns > 0 or status.duration_unit == "整场战斗":
                kept.append(status)
                continue
                # 监听表只装监听节点：掉的是没挂监听的状态，表不用重编（见
                # `AbilityRuntime._mark_listeners_dirty_for_status`）。
            dropped_with_listeners = dropped_with_listeners or bool(status.listeners)
            context.event(
                "移除状态后",
                actor,
                actor,
                f"{status .name }消散",
                values={"状态": status.name, "原因": "到期"},
            )
        if dropped_with_listeners:
            context.mark_listener_index_dirty()
        actor.statuses = kept
        self._sync_derived_attack(actor)

    @staticmethod
    def _healing_blocked(fighter: Fighter) -> bool:
        for status in fighter.statuses:
            if status.name == "禁疗" or bool(status.values.get("禁疗")):
                return True
        return False

    def _use_medicine(self, context: BattleContext, fighter: Fighter) -> None:
        if not fighter.auto_medicine or self._healing_blocked(fighter):
            return
        resources = ("血气", "精神", "神魂")
        while True:
            below: list[tuple[float, str, float, float]] = []
            for resource in resources:
                current, maximum = self._resource_values(fighter, resource)
                if maximum > 0 and current / maximum < fighter.medicine_threshold:
                    below.append((current / maximum, resource, current, maximum))
            if not below:
                break
            selected: tuple[float, str, float, float] | None = None
            candidates: list[tuple[int, str, float]] = []
            for ratio, resource, current, maximum in sorted(below):
                found = []
                for item_id, quantity in fighter.inventory.items():
                    medicine = context.medicine_definitions.get(item_id)
                    if (
                        quantity > 0
                        and medicine is not None
                        and medicine.resource == resource
                    ):
                        found.append((medicine.grade_order, item_id, maximum))
                if found:
                    selected = (ratio, resource, current, maximum)
                    candidates = found
                    break
            if selected is None or not context.consume_response_budget():
                break
            _ratio, resource, before, maximum = selected
            # 同资源多颗：先高品级；品级相同按堆叠键稳定。
            _grade, item_id, _maximum = min(
                candidates, key=lambda value: (-value[0], value[1])
            )
            medicine = context.medicine_definitions[item_id]
            treatment = max(
                0.0,
                float(fighter.value("治疗加成", 100.0))
                / 100.0
                * float(fighter.value("受疗加成", 100.0))
                / 100.0,
            )
            # 治疗加成与受疗加成由恢复原子按资源定义统一结算，这里只给基础量，避免二次乘算。
            amount = maximum * medicine.recovery_percent / 100.0
            fighter.inventory[item_id] -= 1
            fighter.consumed_items[item_id] = fighter.consumed_items.get(item_id, 0) + 1
            context.begin_result_batch(
                f"服丹:{context.action_number}:{fighter.id}:{resource}"
            )
            chain = ResponseChain(context.rng, window="主动")
            use_entry = ResponseEntry(
                entry_id=f"服丹:{context.action_number}:{fighter.id}:{resource}",
                owner_id=fighter.id,
                response_id=90000,
                name="服用丹药",
                available=lambda: fighter.alive,
                resolve=lambda: self._ability_recover_resource(
                    context,
                    fighter,
                    fighter,
                    {
                        "目标": {"能力": "选择目标", "范围": "自身"},
                        "资源": resource,
                        "数值": amount,
                    },
                    1,
                ),
            )
            chain.activate(use_entry)
            previous_response_id = context.current_response_id
            previous_response_entry = context.current_response_entry
            context.current_response_id = 90000
            context.current_response_entry = use_entry.entry_id
            try:
                chain.resolve()
            finally:
                context.current_response_id = previous_response_id
                context.current_response_entry = previous_response_entry
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)
            self._drain_result_windows(context)
            after, _ = self._resource_values(fighter, resource)
            context.event(
                "使用丹药后",
                fighter,
                fighter,
                f"{fighter .name }服用丹药恢复{resource }",
                after - before,
                values={
                    "丹药编号": medicine.medicine_id,
                    "品级编号": medicine.grade_id,
                    "堆叠键": item_id,
                    "资源": resource,
                    "恢复比例": medicine.recovery_percent,
                    "治疗倍率": treatment,
                    "变化前数值": before,
                    "变化后数值": after,
                    "实际数值": after - before,
                },
                tags=("丹药", "恢复", resource),
            )
