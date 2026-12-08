"""行动条与技能 CD 驱动的 JSON 战斗核心。"""

from __future__ import annotations

import copy
from dataclasses import replace
from functools import partial
import math
import random
import sys
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.data import resource_cap_attribute, round_resource

from .models import (
    EventFrame,
    ListenerCandidate,
    ListenerEntry,
    ActionIntent,
    BattleContext,
    CombatCatalog,
    Fighter,
    clamp,
    copy_definition,
    PreparedCombatField,
    PreparedFormation,
    RuntimeCombatantSnapshot,
    RuntimeCombatField,
    RuntimeFormation,
    RuntimeInjury,
    Skill,
    StatusState,
    copy_skills,
)
from .contracts import (
    BattleEvent,
    CombatantResult,
    CombatFieldResult,
    CombatMedicineSpec,
    CombatResult,
    StatusResult,
)
from .card_text import listener_summary
from .damage import DamageEngine
from .damage_settlement import DamageSettlement
from .attribute_pipeline import awaken_percentage
from .capabilities import (
    is_active_node_type,
    is_reactive_node_type,
    split_node_type,
)
from .derivation import DerivationPipeline, DerivationRule
from .elements import neutral_element, root_elements
from .events import (
    ACTION_START,
    ACTION_END,
    ACTION_DECISION_BEFORE,
    ACTION_DECISION_AFTER,
    ACTION_UNDONE,
    ACTION_SKIPPED,
    BATTLE_START,
    BATTLE_END,
    BATTLEFIELD_FORMED,
    TERRAIN_DAMAGED,
    TERRAIN_BEFORE_CHANGE,
    TERRAIN_CHANGED,
    FORM_SWITCHED,
    SKILL_BEFORE,
    SKILL_AFTER,
    SKILL_FAILED,
    SKILL_COOLDOWN_CHANGED,
    SKILL_COOLDOWN_READY,
    NORMAL_ATTACK_BEFORE,
    NORMAL_ATTACK_AFTER,
    PILL_BEFORE,
    PILL_AFTER,
    RESPONSE_FIRED,
    STANCE_FIRED,
    STATUS_REMOVED,
    STATUS_STACK_CHANGED,
    ACTION_GAUGE_CHANGED,
    DEATH_AFTER,
    KILL_AFTER,
    RESPONSE_SKIPPED,
    RESOURCE_RECOVER_AFTER,
)
from .formation_mechanism import FormationMechanism
from .foundation import RESOURCE_FIELDS
from .effective import EffectiveLimits
from .fixed_rules import FixedDamageRule, TargetPriority
from .mechanics import CHAIN_SOURCE_CATEGORIES, AbilityRuntime
from .response_chain import (
    MAX_CHAIN_LINKS,
    ResponseChain,
    ResponseEntry,
    ResponseProvider,
    ResponseWindow,
)

#: 递归派发用的进程递归下限：两层链的上限写在数据里，帧数要跟得上（见 `__init__`）。
RECURSION_LIMIT = 8000

#: 阵法在敌方阵基清空后的修士目标策略；正式战斗每座阵法随机取一个。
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


class BattleEngine(AbilityRuntime, DamageSettlement, FormationMechanism):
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
        #: 基础属性集合来自角色数据：六项基础（含速度）与其中吃成长百分比的项。
        #: 这里只做完整性拦截；5/6 两套集合不再由代码各写一份。
        self._base_attributes = frozenset(self.catalog.base_attributes)
        self._growth_attributes = frozenset(self.catalog.growth_attributes)
        if not self._base_attributes or not self._growth_attributes:
            raise ValueError("战斗基石缺少基础属性或成长基础属性")
        if not self._growth_attributes < self._base_attributes:
            raise ValueError("成长基础属性必须是基础属性的真子集")
        self._attribute_defaults = {
            name: float(definition.get("默认值", 0.0))
            for name, definition in self.catalog.attributes.items()
        }
        self._effective_limits = EffectiveLimits.from_definitions(
            self.catalog.attributes
        )
        self._event_names = frozenset(self.catalog.events)
        self._event_depth_limit = int(self.catalog.action_rules["事件链深度上限"])
        self._ability_depth_limit = int(self.catalog.action_rules["能力链深度上限"])
        # 资源定义在战斗期间只读；资源结算是高频路径，避免每次通过目录映射再做
        # 一层动态查找，同时保留未登记资源的原有报错。
        self._resource_definitions = dict(self.catalog.resources)
        # 恢复资源是最密集的原子路径之一。字段名与上限属性均来自冻结的资源定义，
        # 提前摊平后，战斗内每次读取只需一次资源名查表，仍保留未知资源的报错边界。
        self._resource_runtime = {
            name: (
                definition,
                RESOURCE_FIELDS.get(name),
                resource_cap_attribute(definition),
                float(definition.get("最低值", 0.0) or 0.0),
            )
            for name, definition in self._resource_definitions.items()
        }
        five_elements = self.catalog.five_elements
        self._root_names = root_elements(five_elements)
        self._root_elements = frozenset(self._root_names)
        self._neutral_element = neutral_element(five_elements)
        self._element_generating = {
            str(item["来源"]): str(item["目标"])
            for item in five_elements.get("相生", ())
        }
        self._element_overcoming = {
            str(item["来源"]): str(item["目标"])
            for item in five_elements.get("相克", ())
        }
        # 时序来源层级在装配期生成来源到序位的映射；来源非空、序位非负且各自唯一。
        # setdefault 保留首条来源记录。
        source_layers: dict[str, int] = {}
        for entry in self.catalog.timing.get("来源层级") or ():
            source_layers.setdefault(str(entry.get("来源") or ""), int(entry["序位"]))
        self._source_layers = source_layers
        self._default_damage = DamageEngine(self.catalog.damage_rules, self.catalog.attributes)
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
            "双资源伤害": self._ability_double_damage,
            "百分比派生": self._ability_derived_percentage,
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
            "撤销行动": self._ability_cancel_action,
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
            "事件事实条件": self._condition_event_fact,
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
        }
        self.formation_mechanism = self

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
        event_capture_filter: frozenset[str] | None = None,
    ) -> CombatResult:
        """装配初态、完成主行动，再交付终局快照。"""

        context = self._prepare_battle(
            left=left,
            right=right,
            medicine_definitions=medicine_definitions,
            medicine_selection_strategy=medicine_selection_strategy,
            seed=seed,
            field=field,
            formations=formations,
            event_capture_filter=event_capture_filter,
        )
        # 阵营可能在战斗中清空，终局摘要仍需引用开场的首位参战者。
        left_anchor, right_anchor = context.left, context.right
        self._open_battle(context)
        self._run_action_loop(context, action_limit)
        return self._finalize_battle(context, left_anchor, right_anchor)

    def _prepare_battle(
        self,
        *,
        left: tuple[RuntimeCombatantSnapshot, ...],
        right: tuple[RuntimeCombatantSnapshot, ...],
        medicine_definitions: dict[str, Any],
        medicine_selection_strategy: str,
        seed: int,
        field: PreparedCombatField | None = None,
        formations: tuple[PreparedFormation, ...] = (),
        event_capture_filter: frozenset[str] | None = None,
    ) -> BattleContext:
        if not left or not right:
            raise ValueError("战斗双方都必须至少有一名参战者")
        ids = [str(value.id).strip() for value in (*left, *right)]
        if any(not value for value in ids) or len(ids) != len(set(ids)):
            raise ValueError("参战者 ID 必须非空且不可重复")
        left_fighters = [self._build_fighter(value) for value in left]
        right_fighters = [self._build_fighter(value) for value in right]
        self._share_inventories(left_fighters)
        self._share_inventories(right_fighters)
        runtime_field = self._build_field(field, (*left_fighters, *right_fighters))
        runtime_formations = [self.formation_mechanism.build(value) for value in formations]
        context = BattleContext(
            rng=random.Random(int(seed)),
            left=left_fighters[0],
            right=right_fighters[0],
            medicine_definitions=medicine_definitions,
            medicine_selection_strategy=medicine_selection_strategy,
            damage=self._battle_damage(),
            field=runtime_field,
            left_team=left_fighters,
            right_team=right_fighters,
            formations=runtime_formations,
            event_capture_filter=event_capture_filter,
            event_capture_zero_change_kinds=(
                frozenset(
                    str(definition.get("恢复后事件") or RESOURCE_RECOVER_AFTER)
                    for definition in self._resource_definitions.values()
                )
                | {STATUS_STACK_CHANGED, ACTION_GAUGE_CHANGED}
                if event_capture_filter is not None
                else frozenset()
            ),
        )
        context.engine = self
        context.action_progress = {fighter.id: 0.0 for fighter in context.fighters}
        return context

    def _open_battle(self, context: BattleContext) -> None:
        left_team, right_team = context.left_team, context.right_team
        if context.field is not None:
            self._form_field(context)
        self.formation_mechanism.deploy(context)
        left_names = "、".join(fighter.name for fighter in left_team)
        right_names = "、".join(fighter.name for fighter in right_team)
        context.event(
            BATTLE_START,
            context.left,
            context.right,
            f"{left_names}与{right_names}进入战斗",
            values={
                "左方": [value.id for value in left_team],
                "右方": [value.id for value in right_team],
            },
        )

    def _finalize_battle(
        self,
        context: BattleContext,
        left_anchor: Fighter,
        right_anchor: Fighter,
    ) -> CombatResult:
        """完成通知和战果快照，终局通知不会派生监听。"""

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
        message = "战斗未分胜负"
        if not draw:
            winner_names = "、".join(fighter.name for fighter in left_alive or right_alive)
            message = f"{winner_names}取胜"
        context.event(
            BATTLE_END,
            context.left,
            context.right,
            message,
            values={
                "结果": "未分胜负" if draw else "分出胜负",
                "行动数": context.action_number,
            },
            # 终局纯通知：所有战斗效果已在上一主行动完整收尾，不再派生监听。
            dispatch=False,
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
                self.formation_mechanism.result(value) for value in context.formations
            ),
        )

    @staticmethod
    def _contains_ability(nodes: Any, name: str) -> bool:
        if isinstance(nodes, Mapping):
            if nodes.get("能力") == name:
                return True
            return any(BattleEngine._contains_ability(value, name) for value in nodes.values())
        if isinstance(nodes, (list, tuple, set)):
            return any(BattleEngine._contains_ability(value, name) for value in nodes)
        return False

    def _has_cancel_action(self, context: BattleContext) -> bool:
        return any(
            fighter.alive and self._contains_ability(fighter.passives, "撤销行动")
            for fighter in context.fighters
        )

    def _commit_action_cancel(self, context: BattleContext) -> None:
        snapshot = context.action_checkpoint
        if snapshot is None:
            context.cancel_action_pending = False
            return
        self._restore_action_checkpoint(context, snapshot)
        context.cancel_action_pending = False
        context.action_checkpoint = None
        context.event(
            ACTION_UNDONE,
            context.left,
            context.right,
            "春秋蝉撤销了本次行动",
            values={"行动": context.action_number, "回溯": True},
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
            context.cancel_action_pending = False
            context.action_checkpoint = (
                self._transaction_snapshot(context)
                if (
                    not context.cancel_action_used
                    and self._has_cancel_action(context)
                )
                else None
            )
            with self.root_chain(context):
                self._take_action(context, actor)
            if context.cancel_action_pending:
                self._commit_action_cancel(context)
            context.action_checkpoint = None
            self._release_completed_roots(context)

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
                raise ValueError(f"同一库存归属提交了不同库存快照:{owner_id }")
            shared = declared[0] if declared else {}
            for member in members:
                member.inventory = shared

    def _battle_damage(self) -> DamageEngine:
        rules = dict(self.catalog.damage_rules)
        return DamageEngine(rules, self.catalog.attributes)

    def _build_field(
        self,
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
            growth_attributes=self._growth_attributes,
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
            BATTLEFIELD_FORMED,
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
            TERRAIN_DAMAGED,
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
                TERRAIN_BEFORE_CHANGE,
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
                TERRAIN_CHANGED,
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
        `持续行动` 的形态到点自动回，`0` 表示不自动回。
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
        self._sync_derived_attack(actor)
        context.event(
            FORM_SWITCHED,
            actor,
            actor,
            f"{actor .name }的[{before }]到点散去",
            values={
                "原形态": before,
                "形态": actor.form,
            },
        )

    def _take_action(self, context: BattleContext, actor: Fighter) -> None:
        with self.root_chain(context):
            self._take_action_body(context, actor)

    def _begin_action(
        self, context: BattleContext, actor: Fighter
    ) -> tuple[dict[str, tuple[int, int]], Fighter]:
        """行动开始阶段：刷新预算、形态、冷却、开场恢复与自动用药。"""

        cooldowns_at_start = {key: (value, actor.cooldown_versions.get(key, 0))
                              for key, value in actor.cooldowns.items() if value > 0}
        # 仅持有者自己的主行动刷新其预算；其他人的行动、追加攻击不刷新。
        context.support_window = {
            key: value
            for key, value in context.support_window.items()
            if key[0] != actor.id
        }
        self._expire_form(context, actor)
        # 兵势 1–6 阶的百分比派生是「按当前档位」的值，不是可无限累加的成长：
        # 每次自己行动开始时清空重算（全库只有武器用 百分比派生，见 data 里的用法）。
        actor.derived_percentages.clear()
        target = context.opponent_of(actor)
        context.event(
            ACTION_START,
            actor,
            actor,
            f"{actor .name }开始行动",
            values={
                "行动": context.action_number,
                "行动者": actor.id,
                # 前瞻队列：actor 进度已在 _next_actor 归零，此刻排序即「接下来谁先动」。
                # 前端竖行动条按此排队（星铁式），队首是下一位行动者。
                "前瞻队列": self._queue_order(context, 8),
            },
        )
        self._recover_at_action_start(context, actor)
        self._tick_cooldowns(context, actor, cooldowns_at_start)
        if not self._action_restricted(context, actor, "使用丹药"):
            self._use_medicine(context, actor)
        return cooldowns_at_start, target

    def _confirm_action(
        self,
        context: BattleContext,
        actor: Fighter,
        target: Fighter,
        intent: "ActionIntent",
    ) -> Fighter:
        """决策确认阶段：决策前后事件、控制改写、落定目标、开启结果批次。"""

        context.action_intent = intent
        planned_target = context.fighter_by_id(intent.target_combatant_id) or target
        decision = context.event(
            ACTION_DECISION_BEFORE,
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
        self._apply_control_intent(context, actor, intent)
        context.event(
            ACTION_DECISION_AFTER,
            actor,
            context.fighter_by_id(intent.target_combatant_id) or planned_target,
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
        return actual_target

    def _take_action_body(self, context: BattleContext, actor: Fighter) -> None:
        cooldowns_at_start, target = self._begin_action(context, actor)
        intent = self._decide_action(context, actor, target)
        actual_target = self._confirm_action(context, actor, target, intent)
        self._execute_action(context, actor, actual_target, intent)
        self._finish_action(context, actor, actual_target)

    def _execute_active_action(
        self,
        context: BattleContext,
        actor: Fighter,
        actual_target: Fighter,
        intent: ActionIntent,
    ) -> None:
        """主动行动执行：技能/普攻与响应链；结果批次由 _execute_action 收尾。"""

        skill = (
            self._skill_by_key(actor, intent.skill_key)
            if intent.action == "技能"
            else None
        )

        spirit_cost = self._skill_spirit_cost(actor, skill) if skill else 0
        started = skill is not None and self._begin_skill(
            context, actor, actual_target, skill, triggered=False
        )
        if skill is not None and not started:
            skill = None
            spirit_cost = 0
        if actor.alive:
            pre_kind = SKILL_BEFORE if skill is not None else NORMAL_ATTACK_BEFORE
            frame = EventFrame(pre_kind, actor, actual_target, {
                "事件": pre_kind, "来源": actor.id, "承受者": actual_target.id,
                "原始数值": 0.0, "当前数值": 0.0,
                "行动者": actor.id, "目标ID": actual_target.id,
                "行动类型": "技能" if skill else "普通攻击",
                **({"技能": skill.name, "技能键": skill.key,
                    "精神消耗": spirit_cost} if skill else {}),
            }, set(skill.tags if skill else ("普通攻击",)))
            anchor = (actual_target.id, actual_target.side)

            def resolve_behavior() -> None:
                if skill is not None:
                    self._cast_skill(context, actor, frame.target, skill,
                        pre_paid=True, paid_spirit_cost=spirit_cost,
                        pre_frame=frame, target_anchor=anchor)
                else:
                    self._basic_attack(context, actor, frame.target, pre_frame=frame,
                        target_anchor=anchor)

            def active_available() -> bool:
                if not actor.alive:
                    context.skip_reason = "来源已死亡或退场"
                    return False
                return True

            response_id = skill.response_id if skill and skill.response_id else 99999
            entry = ResponseEntry(
                entry_id=f"主动:{context.action_number}:{actor.id}:{skill.key if skill else '普通攻击'}",
                owner_id=actor.id, response_id=response_id,
                name=skill.name if skill else "普通攻击",
                available=active_available, resolve=resolve_behavior,
            )
            previous_response = (context.current_response_id,
                context.current_response_entry, context.current_response_order)
            previous_chain = (context.current_chain, context.current_chain_state,
                context.current_chain_window, context.suppress_pre_chain_kind)
            context.current_response_id = response_id
            context.current_response_entry = entry.entry_id
            context.current_response_order = entry.entry_id
            context.event_stack.append(frame)
            context.event_depth += 1
            try:
                pre_entries = (() if skill and skill.extreme else
                    self._active_pre_entries(context, frame))
                context.suppress_pre_chain_kind = pre_kind
                root_id = context.current_root_chain_id
                chain = ResponseChain(context.rng, root_id=root_id, window="主动")
                self._register_chain(context, chain)
                chain.activate(entry, state=frame.facts)
                context.current_chain = chain
                context.current_chain_window = chain.window
                if skill and skill.extreme:
                    self._bind_chain_state(context, chain.links[0])
                    previous_suppress = context.suppress_result_windows
                    context.suppress_result_windows = True
                    try:
                        resolve_behavior()
                    finally:
                        context.suppress_result_windows = previous_suppress
                        context.pending_results.clear()
                else:
                    for response in ResponseWindow(context.rng).order(pre_entries):
                        if not chain.activate(response, state=frame.facts) and chain.sealed:
                            break

                    def bind_active_state(link):
                        self._bind_chain_state(context, link)
                        context.current_chain_state.update(frame.facts)
                        context.current_chain_state["目标ID"] = frame.target.id
                        context.current_chain_state["承受者"] = frame.target.id

                    chain.resolve(before_link=bind_active_state,
                        on_skip=lambda link: self._record_response_skip(
                            context, link, context.current_chain_state))
            finally:
                context.event_stack.pop()
                context.event_depth -= 1
                (context.current_chain, context.current_chain_state,
                    context.current_chain_window, context.suppress_pre_chain_kind) = previous_chain
                (context.current_response_id, context.current_response_entry,
                    context.current_response_order) = previous_response

    def _execute_action(
        self,
        context: BattleContext,
        actor: Fighter,
        actual_target: Fighter,
        intent: ActionIntent,
    ) -> None:
        """行动执行阶段：技能/普攻、响应链与结果批次；收尾仍由调用方负责。"""

        try:
            if intent.cancelled or self._action_restricted(context, actor, "行动"):
                context.event(
                    ACTION_SKIPPED,
                    actor,
                    actor,
                    f"{actor .name }未能行动",
                    values={"行动者": actor.id, "行动类型": intent.action},
                )
            else:
                self._execute_active_action(context, actor, actual_target, intent)
        finally:
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)
            self._drain_result_windows(context)

    def _finish_action(
        self, context: BattleContext, actor: Fighter, actual_target: Fighter
    ) -> None:
        """行动收尾阶段：极应对、生命周期、行动结束、阵法轮转、结果窗口。"""

        self._resolve_extreme_responses(context)
        context.action_intent = None
        self._advance_lifecycles(context, actor)
        context.event(
            ACTION_END,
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
            dropped = 0
            while context.pending_extreme_responses and processed < MAX_CHAIN_LINKS:
                callbacks = tuple(context.pending_extreme_responses)
                context.pending_extreme_responses.clear()
                for callback_index, (owner_id, callback) in enumerate(callbacks):
                    owner = context.fighter_by_id(owner_id)
                    if owner is None or not owner.alive:
                        continue
                    callback()
                    processed += 1
                    if processed >= MAX_CHAIN_LINKS:
                        dropped += len(callbacks) - callback_index - 1
                        break
            dropped += len(context.pending_extreme_responses)
            if dropped:
                context.event(RESPONSE_SKIPPED, context.left, context.right, "极应对队列达到上限，跳过剩余响应",
                    amount=dropped, values={"原因": "极应对队列达到上限", "实际数值": dropped}, dispatch=False)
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
            RESPONSE_FIRED,
            owner,
            target,
            {
                "应对": reaction.name,
                "根链": context.current_root_chain_id,
                "链根": context.current_root_chain_id,
                "响应ID": reaction.response_id,
                "来源": owner.id,
                "目标": target.id,
            },
            set(),
        )
        pairs = [
            (index, listener)
            for index, listener in enumerate(
                self._compiled_listeners(context).get(RESPONSE_FIRED, ())
            )
            if listener.source_category == "真意"
            and not any("行动" in status.action_limits for status in listener.owner.statuses)
        ]
        if not pairs:
            return frame, ()
        return frame, self._event_response_entries(context, frame, pairs)

    def _run_reaction_listeners(
        self, context: BattleContext, frame: EventFrame, pairs: Sequence[ListenerCandidate]
    ) -> None:
        """功法类型=应对：条件满足时各自另开一条链，不并入当前事件链。"""

        ordered: list[tuple[int, ListenerCandidate]] = []
        for pair in pairs:
            node = pair[1].node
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
            with self.response_root(context, independent=True):
                entries = self._event_response_entries(context, frame, [pair])
                for entry in ResponseWindow(context.rng).order(entries):
                    # 功法应对带冷却/精神代价：冷却中或精神不足时，本次应对根本不会发动，
                    # 却仍会走完 activate 并在 resolve 里静默 return，留下「发动了但啥也没
                    # 发生」的假事件。这里在入链前先做同款代价检查（与 resolve 闭包一致），
                    # 不满足就直接跳过，不消耗响应预算、不记录、不 resolve。
                    if self._reaction_cost_blocked(pair[1], entry.response_id):
                        continue
                    root_id = context.current_root_chain_id
                    chain = ResponseChain(context.rng, root_id=root_id, window="应对")
                    self._register_chain(context, chain)
                    if not chain.activate(entry, state=frame.facts):
                        continue
                    response_owner = context.fighter_by_id(entry.owner_id) or frame.source
                    response_frame, responders = self._reaction_response_entries(
                        context, response_owner, frame.target, entry
                    )
                    for responder in responders:
                        if not chain.activate(responder, state=response_frame.facts) and chain.sealed:
                            break
                    context.event_count += 1
                    context.record_event_kind(RESPONSE_FIRED)
                    # `entry.name` 是触发点（监听节点没有「名称」时 fallback 到事件名，
                    # 如「受到伤害后」），玩家读不出是哪张卡在应对；改取监听条目的
                    # `source_ability`（来源卡名，如「回气再战」），才是真正的因果主语。
                    # `text` 只存 card_text 解释出的效果摘要（「这张卡发动时做了什么」），
                    # 由动画层拼成「XX发动[卡名],摘要」；摘要空时退回 kind，动画层据此
                    # 不附后半句。
                    summary = listener_summary(pair[1].node)
                    context.events.append(
                        BattleEvent(
                            turn=context.action_number,
                            kind=RESPONSE_FIRED,
                            source=response_owner.name,
                            target=frame.target.name,
                            text=summary or RESPONSE_FIRED,
                            amount=0,
                            values={
                                "应对": pair[1].source_ability,
                                "根链": root_id,
                                "链根": root_id,
                                "链窗口": "应对",
                                "链窗口编号": chain.window_id,
                                "父链窗口编号": chain.parent_window_id,
                                "链节": 1,
                                "响应ID": entry.response_id,
                                "来源": response_owner.id,
                                "目标": frame.target.id,
                                "原事件": frame.kind,
                                "极": "否",
                                "挂起": "否",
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
        listener: ListenerEntry,
    ) -> None:
        """战丹：一次性触发，效果不可响应，结果窗口可响应。"""

        activation = listener.activation_key
        status_name = listener.source_ability
        for status in tuple(owner.statuses):
            if status.name != status_name:
                continue
            owner.statuses.remove(status)
            self._sync_derived_attack(owner)
            context.mark_listener_index_dirty()
            context.event(
                STATUS_REMOVED,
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
            context.current_ability = listener.source_ability
            context.current_build_instance = listener.build_instance
            context.current_element_composition = dict(listener.element_composition)
            context.trigger_stack.add(activation)
            try:
                self._run_effects(
                    context,
                    owner,
                    frame.target,
                    listener.effects,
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

    def _listener_interval_available(self, context: BattleContext, node: Mapping[str, Any],
                                     activation: tuple[str, ...]) -> bool:
        limit = int(node.get("自身行动间隔最多触发", 0) or 0)
        if limit and context.support_window.get(activation, 0) >= limit:
            self._note_trigger_miss(context, node, activation, "自身行动间隔次数已满")
            return False
        return True

    @staticmethod
    def _count_listener_interval(context: BattleContext, node: Mapping[str, Any],
                                 activation: tuple[str, ...]) -> None:
        if int(node.get("自身行动间隔最多触发", 0) or 0):
            context.support_window[activation] = context.support_window.get(activation, 0) + 1
        # 名额变化使候选缓存重新检查，避免本事件的旧筛选结果被后续事件复用。
        context.listener_budget_version += 1

    def _run_internal_listeners(
        self, context: BattleContext, frame: EventFrame, pairs: Sequence[ListenerCandidate]
    ) -> None:
        """物品/状态/战场环境的链外触发：事件链后直接执行，不进入响应链。"""

        for _position, listener in pairs:
            source_category = listener.source_category
            if source_category in CHAIN_SOURCE_CATEGORIES:
                continue
            node = listener.node
            owner = listener.owner
            if not owner.alive:
                continue
            parties = {
                "来源": frame.source,
                "承受者": frame.target,
                "行动者": frame.source,
            }
            if not self._listener_relation_matches(owner, node, parties):
                continue
            activation = listener.activation_key
            if not self._listener_interval_available(context, node, activation):
                continue
            conditions = listener.conditions
            if conditions:
                # 兵势使用武器自身的计量作用域，即使事件由另一张卡触发。
                previous_instance = context.current_build_instance
                if source_category == "兵势":
                    context.current_build_instance = listener.build_instance
                try:
                    allowed = self._conditions_allow(
                        context,
                        owner,
                        frame.target,
                        conditions,
                        frame.amount,
                        frame.facts,
                        tuple(frame.tags),
                    )
                finally:
                    context.current_build_instance = previous_instance
                if not allowed:
                    continue
            per_action = listener.action_limit
            per_battle = listener.battle_limit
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
            self._count_listener_interval(context, node, activation)
            if source_category == "战丹":
                self._run_war_pill_effect(context, frame, owner, listener)
                continue
            previous_ability = context.current_ability
            previous_instance = context.current_build_instance
            previous_composition = context.current_element_composition
            context.current_ability = listener.source_ability
            context.current_build_instance = listener.build_instance
            context.current_element_composition = dict(listener.element_composition)
            context.trigger_stack.add(activation)
            try:
                self._run_effects(
                    context,
                    owner,
                    frame.target,
                    listener.effects,
                    listener.power_multiplier,
                    event_amount=frame.amount,
                    event_values=frame.facts,
                    tags=tuple(frame.tags),
                )
            finally:
                context.trigger_stack.discard(activation)
                context.current_ability = previous_ability
                context.current_build_instance = previous_instance
                context.current_element_composition = previous_composition

    def _admit_listener(self, context: BattleContext, listener: ListenerEntry,
                        source_id: str, eligible: Callable[[], bool]) -> bool:
        """候选合法入链后才占发动名额；后续取消/失效不返还。"""
        node, activation = listener.node, listener.activation_key
        if not eligible():
            self._note_trigger_miss(context, node, activation, context.skip_reason or "准入条件失效")
            context.skip_reason = ""
            return False
        if not self._listener_interval_available(context, node, activation):
            return False
        source_key = (activation, source_id)
        checks = (
            (listener.action_limit, context.trigger_counts.get(activation, 0), "每回合次数已满"),
            (listener.battle_limit, context.battle_trigger_counts.get(activation, 0), "每场次数已满"),
            (listener.chain_limit, context.response_chain_counts.get(activation, 0), "同一根链次数已满"),
            (listener.source_chain_limit, context.response_chain_source_counts.get(source_key, 0), "同源根链次数已满"),
        )
        for limit, used, reason in checks:
            if limit and used >= limit:
                self._note_trigger_miss(context, node, activation, reason)
                return False
        if not context.consume_response_budget():
            self._note_trigger_miss(context, node, activation, "响应预算已满")
            return False
        for counts in (context.trigger_counts, context.battle_trigger_counts, context.response_chain_counts):
            counts[activation] = counts.get(activation, 0) + 1
        if checks[-1][0]:
            context.response_chain_source_counts[source_key] = context.response_chain_source_counts.get(source_key, 0) + 1
        self._count_listener_interval(context, node, activation)
        return True

    def _defer_extreme_response(
        self,
        context: BattleContext,
        entry: ResponseEntry,
        *,
        ability_name: str = "",
        target_id: str = "",
        response_id: int = 0,
    ) -> None:
        if entry.on_activate is not None and not entry.on_activate():
            return
        root_id = context.current_root_chain_id
        frame = context.event_stack[-1] if context.event_stack else None
        # 极应对是「挂起延迟结算」：不立即发动，等行动链结束后链外统一结算。
        # 战报要显式记一条「应对发动后」，带「极/挂起」标记，前端才能区分
        # 「极应对（延迟）」与「普通应对（立即另开链）」——否则玩家看不出这一发被挂起了。
        owner = context.fighter_by_id(entry.owner_id)
        if owner is not None:
            context.event_count += 1
            context.events.append(
                BattleEvent(
                    turn=context.action_number,
                    kind=RESPONSE_FIRED,
                    source=owner.name,
                    target=target_id or "",
                    text=ability_name or RESPONSE_FIRED,
                    amount=0,
                    values={
                        "应对": ability_name,
                        "根链": root_id,
                        "链根": root_id,
                        "链窗口": "应对",
                        "响应ID": response_id,
                        "来源": owner.id,
                        "目标": target_id,
                        "原事件": frame.kind if frame else "",
                        "极": "是",
                        "挂起": "是",
                    },
                    tags=("应对",),
                    ability=ability_name,
                    source_id=owner.id,
                    target_combatant_id=target_id,
                )
            )

        def resolve() -> None:
            with self.response_root(context, root_id=root_id):
                previous_state = context.current_chain_state
                context.current_chain_state = {}
                previous_skill = frame.source.current_skill if frame else ""
                if frame is not None:
                    context.event_stack.append(frame)
                    context.event_depth += 1
                    if frame.kind == SKILL_AFTER:
                        frame.source.current_skill = str(frame.facts.get("技能键") or "")
                try:
                    if entry.available is None or entry.available():
                        entry.resolve()
                finally:
                    context.current_chain_state = previous_state
                    if frame is not None:
                        frame.source.current_skill = previous_skill
                        context.event_depth -= 1
                        context.event_stack.pop()

        context.pending_extreme_responses.append((entry.owner_id, resolve))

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
        *, use_chain_state: bool = True,
    ) -> bool:
        state = (context.current_chain_state if use_chain_state else {}) or facts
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

    def _reaction_cost_blocked(
        self, listener: ListenerEntry, response_id: int
    ) -> bool:
        """功法应对是否因冷却/精神不足无法发动（真意应式不受此限）。

        与 `_run_reaction_listeners` 里 resolve 闭包的代价检查保持同一套口径：
        冷却中或精神不足以支付本次消耗时返回 True，调用方据此不记录「应对发动后」、
        也不 resolve，避免战报出现「发动了但啥也没发生」的假事件。
        """
        if listener.source_category != "功法":
            return False
        owner = listener.owner
        node = listener.node
        cooldown_key = f"应对:{response_id}"
        if owner.cooldowns.get(cooldown_key, 0) > 0:
            return True
        reactive_spirit = max(0.0, float(node.get("精神消耗", 0)))
        cost = max(
            0.0,
            reactive_spirit * max(0.0, 1 - self._percent(owner, "精神消耗修正")),
        )
        if cost > 0 and owner.spirit < cost:
            return True
        return False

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
    def _record_response_skip(context: BattleContext, link: object,
                              state_override: Mapping[str, Any] | None = None) -> None:
        """把“这一节为什么没执行”写进战报，不触发新事件链。"""

        entry = getattr(link, "entry", None)
        if entry is None:
            return
        owner = context.fighter_by_id(str(entry.owner_id))
        state = state_override if state_override is not None else (getattr(link, "input_state", {}) or {})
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
        context.record_event_kind(RESPONSE_SKIPPED)
        context.events.append(
            BattleEvent(
                turn=context.action_number,
                kind=RESPONSE_SKIPPED,
                source=owner.name if owner is not None else str(entry.owner_id),
                target=(
                    target.name if target is not None else skip_target_combatant_id
                ),
                text=f"{entry.name}未执行：{context.skip_reason or '条件或目标不再满足'}",
                amount=0,
                values={
                    "响应条目": entry.entry_id,
                    "根链": context.current_root_chain_id,
                    "链根": context.current_root_chain_id,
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

    def _active_pre_entries(
        self,
        context: BattleContext,
        frame: EventFrame,
    ) -> tuple[ResponseEntry, ...]:
        """收集主动前置响应；与最终结算共享同一可改写事件帧。"""

        kind = frame.kind
        pairs = [
            (index, listener)
            for index, listener in enumerate(self._compiled_listeners(context).get(kind, ()))
            if listener.source_category == "真意"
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
        *, use_chain_state: bool = True,
    ) -> bool:
        """各阶段重检确定性条件；随机叶子沿用本候选的采样结果。"""

        state = (context.current_chain_state if use_chain_state else {}) or frame.facts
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
        self, context: BattleContext, frame: EventFrame, pairs: Sequence[ListenerCandidate]
    ) -> tuple[ResponseEntry, ...]:
        """事件窗口：在事件结算体内先跑带响应ID的应式。"""

        entries: list[ResponseEntry] = []
        seen: set[str] = set()
        parties = {"来源": frame.source, "承受者": frame.target, "行动者": frame.source}
        for _position, listener in pairs:
            node = listener.node
            response_id = node.get("响应ID")
            if (
                response_id is None
                or str(node.get("响应方式") or "结果窗口") != "事件窗口"
            ):
                continue
            owner = listener.owner
            activation = listener.activation_key
            if not owner.alive:
                self._note_trigger_miss(context, node, activation, "持有者已死亡")
                continue
            if not self._listener_relation_matches(owner, node, parties):
                self._note_trigger_miss(context, node, activation, "关系不匹配")
                continue
            if activation in seen:
                continue
            if not self._listener_interval_available(context, node, activation):
                continue
            allowed, conditions = self._sample_response_conditions(
                context, owner, frame.target, listener.conditions, frame.amount,
                frame.facts, tuple(frame.tags),
            )
            if not allowed:
                self._note_trigger_miss(context, node, activation, "条件不满足")
                continue
            chain_limit = listener.chain_limit
            if (
                chain_limit
                and context.response_chain_counts.get(activation, 0) >= chain_limit
            ):
                self._note_trigger_miss(context, node, activation, "同一连锁次数已满")
                continue
            source_limit = listener.source_chain_limit
            source_key = (activation, frame.source.id)
            if (
                source_limit
                and context.response_chain_source_counts.get(source_key, 0)
                >= source_limit
            ):
                self._note_trigger_miss(context, node, activation, "同源连链次数已满")
                continue
            per_action = listener.action_limit
            per_battle = listener.battle_limit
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
            seen.add(activation)
            effects = listener.effects
            source_ability = listener.source_ability
            build_instance = listener.build_instance
            composition = listener.element_composition
            # 应对（功法）独立带代价：精神消耗 + 冷却。真意的「应式」是纯被动，不带代价。
            source_category = listener.source_category
            reactive_spirit = max(0.0, float(node.get("精神消耗", 0)))
            reactive_cooldown = max(0, int(node.get("冷却行动", 0)))
            # 极轴：类型字段直接带（极应对/极应式）。极应对延迟结算、极应式封链，
            # 战报要把这两条显式写进事件 values，否则前端读不出「挂起/封链」差异。
            _node_axis, node_extreme = split_node_type(node.get("类型"))
            seals_chain = bool(node.get("封链")) or (
                node_extreme == "极" and source_category == "真意"
            )

            def resolve(
                *,
                owner=owner,
                effects=effects,
                activation=activation,
                source_ability=source_ability,
                build_instance=build_instance,
                composition=composition,
                response_id=response_id,
                power_multiplier=listener.power_multiplier,
                source_category=source_category,
                reactive_spirit=reactive_spirit,
                reactive_cooldown=reactive_cooldown,
                node_extreme=node_extreme,
                seals_chain=seals_chain,
            ) -> None:
                # 应对独立代价：冷却中或精神不足，本次应对不发动（真意应式不受此限）。
                cost = 0.0
                cooldown_key = ""
                if source_category == "功法":
                    cooldown_key = f"应对:{response_id}"
                    if owner.cooldowns.get(cooldown_key, 0) > 0:
                        return
                    cost = max(
                        0.0,
                        reactive_spirit
                        * max(0.0, 1 - self._percent(owner, "精神消耗修正")),
                    )
                    if cost > 0 and owner.spirit < cost:
                        return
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
                    # 真意应式是「插入当前链」的响应能力，引擎原先只跑效果、不记「发动」
                    # 事件，玩家在战报里看不出是哪个真意应式起了作用。这里在跑效果前
                    # 补一条「应式发动后」，只进事件流供战报展示，不改任何结算逻辑。
                    if source_category == "真意":
                        context.event_count += 1
                        context.events.append(
                            BattleEvent(
                                turn=context.action_number,
                                kind=STANCE_FIRED,
                                source=owner.name,
                                target=frame.target.name,
                                text=source_ability or STANCE_FIRED,
                                amount=0,
                                values={
                                    "应式": source_ability,
                                    "根链": context.current_root_chain_id,
                                    "链根": context.current_root_chain_id,
                                    "链窗口": context.current_chain_window,
                                    "链窗口编号": context.current_chain.window_id if context.current_chain else "",
                                    "父链窗口编号": context.current_chain.parent_window_id if context.current_chain else "",
                                    "链节": context.current_chain_state.get("链节", 0),
                                    "响应ID": response_id,
                                    "来源": owner.id,
                                    "目标": frame.target.id,
                                    "原事件": frame.kind,
                                    "极": node_extreme,
                                    "封链": seals_chain,
                                },
                                tags=("应式",),
                                ability=context.current_ability,
                                source_id=owner.id,
                                target_combatant_id=frame.target.id,
                            )
                        )
                    # 应对独立扣神（真意应式不扣）。放在触发栈内，保证扣神失败也能正确回滚上下文。
                    if source_category == "功法" and cost > 0:
                        if not self._ability_consume_resource(
                            context,
                            owner,
                            owner,
                            {
                                "目标": {"能力": "选择目标", "范围": "自身"},
                                "资源": "精神",
                                "数值": cost,
                                "不足时是否失败": True,
                            },
                            1,
                        ):
                            return
                    state = context.current_chain_state or frame.facts
                    self._run_effects(
                        context,
                        owner,
                        self._state_target(context, state, frame.target),
                        effects,
                        power_multiplier,
                        event_amount=frame.amount,
                        event_values=state,
                        tags=tuple(frame.tags),
                    )
                    # 应对独立落冷却（真意应式不落）。效果跑完才落，与主动技能 `_begin_skill` 对齐。
                    if source_category == "功法" and reactive_cooldown > 0:
                        reduction = self._percent(owner, "冷却缩减")
                        raw = reactive_cooldown * (1 - reduction)
                        nearest = round(raw)
                        if math.isclose(raw, nearest, rel_tol=0, abs_tol=1e-12):
                            raw = nearest
                        rounding = self.catalog.action_rules["技能冷却"]["余数处理"]
                        cooldown_value = max(
                            0,
                            math.ceil(raw)
                            if rounding == "向上取整"
                            else int(raw),
                        )
                        self._set_skill_cooldown(owner, cooldown_key, cooldown_value)
                finally:
                    context.trigger_stack.discard(activation)
                    context.current_ability = previous_ability
                    context.current_build_instance = previous_instance
                    context.current_element_composition = previous_composition
                    context.current_response_id = previous_response_id
                    context.current_response_entry = previous_response_entry

            stable_conditions = conditions
            eligible = partial(self._event_entry_available, context, owner, frame, node,
                               stable_conditions, use_chain_state=False)
            entry = ResponseEntry(
                entry_id=f"事件:{frame.kind}:{activation}:{response_id}",
                on_activate=partial(self._admit_listener, context, listener, frame.source.id, eligible),
                tail_available=eligible,
                owner_id=owner.id,
                response_id=response_id,
                name=str(node.get("名称") or frame.kind),
                seals_chain=seals_chain,
                available=partial(
                    self._event_entry_available, context, owner, frame, node, conditions
                ),
                resolve=resolve,
            )
            if node_extreme == "极" and source_category == "功法":
                if self._reaction_cost_blocked(listener, response_id):
                    continue
                self._defer_extreme_response(
                    context,
                    entry,
                    ability_name=source_ability,
                    target_id=frame.target.id if frame.target else "",
                    response_id=response_id,
                )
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
                parties = {"来源": source, "承受者": target, "行动者": source}
                for listener in self._compiled_listeners(context).get(str(kind), ()):
                    owner = listener.owner
                    if not owner.alive:
                        continue
                    node = listener.node
                    response_id = node.get("响应ID")
                    if (
                        response_id is None
                        or str(node.get("响应方式") or "结果窗口") != "结果窗口"
                    ):
                        continue
                    # 链外来源只在事件当刻执行；它们若也声明结果窗口，会与内部触发
                    # 各跑一次。结果窗口只收进链的功法/真意。
                    if listener.source_category not in CHAIN_SOURCE_CATEGORIES:
                        continue
                    if not self._listener_relation_matches(owner, node, parties):
                        continue
                    activation = listener.activation_key
                    if activation in seen:
                        continue
                    if not self._listener_interval_available(context, node, activation):
                        continue
                    allowed, conditions = self._sample_response_conditions(
                        context, owner, target, listener.conditions, amount, facts, tags
                    )
                    if not allowed:
                        continue
                    chain_limit = listener.chain_limit
                    if (
                        chain_limit
                        and context.response_chain_counts.get(activation, 0)
                        >= chain_limit
                    ):
                        continue
                    source_limit = listener.source_chain_limit
                    source_key = (activation, source.id)
                    if (
                        source_limit
                        and context.response_chain_source_counts.get(source_key, 0)
                        >= source_limit
                    ):
                        continue
                    per_action = listener.action_limit
                    per_battle = listener.battle_limit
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
                    seen.add(activation)
                    effects = listener.effects
                    source_ability = listener.source_ability
                    build_instance = listener.build_instance
                    composition = listener.element_composition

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
                        response_id=response_id,
                        kind=kind,
                        power_multiplier=listener.power_multiplier,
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
                                power_multiplier,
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

                    stable_conditions = conditions
                    eligible = partial(self._result_entry_available, context, owner, source,
                        target, node, stable_conditions, facts, amount, tags, use_chain_state=False)
                    entry = ResponseEntry(
                        entry_id=f"{activation}:{kind}:{response_id}",
                        on_activate=partial(self._admit_listener, context, listener, source.id, eligible),
                        tail_available=eligible,
                        owner_id=owner.id,
                        response_id=response_id,
                        name=str(node.get("名称") or kind),
                        seals_chain=bool(node.get("封链"))
                        or (
                            split_node_type(node.get("类型"))[1] == "极"
                            and listener.source_category == "真意"
                        ),
                        available=partial(
                            self._result_entry_available,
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
                        split_node_type(node.get("类型"))[1] == "极"
                        and listener.source_category == "功法"
                    ):
                        self._defer_extreme_response(
                            context,
                            entry,
                            ability_name=source_ability,
                            target_id=target.id,
                            response_id=response_id,
                        )
                    else:
                        entries.append(entry)
        return tuple(entries)

    def _drain_result_windows(self, context: BattleContext) -> None:
        """消费合并结果事件；未接线时丢弃，避免结果堆积。"""

        if not context.chain_active:
            with self.root_chain(context):
                self._drain_result_windows(context)
            return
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
                with self.response_root(context, root_id=int(merged.get("链根") or 0)):
                    entries = tuple(provider.entries_for(context, merged))
                    if not entries:
                        continue
                    self._resolve_response_window(context, "结果", entries, merged)
                processed += 1
            if context.pending_results:
                dropped = len(context.pending_results)
                context.event(RESPONSE_SKIPPED, context.left, context.right, "结果窗口达到上限，跳过剩余派生窗口",
                    amount=dropped, values={"原因": "结果窗口达到上限", "实际数值": dropped}, dispatch=False)
                context.pending_results.clear()
        finally:
            context.result_drain_depth = 0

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
            )
            if not targets:
                continue
            skills = self._select_skills(context, actor, rule.get("技能"))
            action = str(rule.get("行动") or ("技能" if skills else "普通攻击"))
            if action == "技能":
                skills = [key for key in skills if (candidate := self._skill_by_key(actor, key))
                    and self._skill_cast_allowed(context, actor, candidate)
                    and self._skill_has_targets(context, actor, targets[0], candidate)]
                if not skills:
                    continue
            return ActionIntent(
                actor.id, action, targets[0].id, skills[0] if skills else ""
            )
        skill = self._next_skill_from_cursor(actor, context, preferred)
        fallback = str(self.catalog.action_rules["主动技能轮转"]["游标"]["无可用行动"])
        return ActionIntent(
            actor.id,
            "技能" if skill else fallback,
            preferred.id,
            skill.key if skill else "",
        )

    def _next_skill_from_cursor(self, actor: Fighter, context: BattleContext | None = None,
                                target: Fighter | None = None) -> Skill | None:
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
                if context is not None and target is not None and not self._skill_has_targets(
                    context, actor, target, skill
                ):
                    continue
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
                self.catalog.action_rules["主动技能轮转"]["游标"]["发动后偏移"]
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
            bloodline_percentages = self._bloodline.bloodline_percentages(snapshot.dna)
            bloodline_awaken_percentages = self._bloodline.bloodline_percentages(
                snapshot.dna, awakenable=True
            )
        else:
            bloodline_percentages = {}
            bloodline_awaken_percentages = {}
        target_priority = self._collect_target_priority(snapshot.techniques)
        # 开场余额按常驻装配上限结算，战前状态随后才影响有效上限。
        resource_limits = {"血气上限", "精神上限", "神魂上限"}
        opening_attributes = (
            self._effective_limits.apply(DerivationPipeline(derivation_rules).apply(derivation_base))
            if any(rule.target in resource_limits for rule in overflow_rules)
            else attributes
        )
        health_max = max(1.0, opening_attributes.get("血气上限", 1))
        spirit_max = max(0.0, opening_attributes.get("精神上限", 0))
        soul_max = max(0.0, opening_attributes.get("神魂上限", 0))
        fighter = Fighter(
            id=str(snapshot.id),
            name=str(snapshot.name or "无名参战者"),
            attributes=attributes,
            limits=self._effective_limits,
            health=round_resource(clamp(
                health_max if snapshot.health is None else snapshot.health,
                0,
                health_max,
            )),
            spirit=round_resource(clamp(
                spirit_max if snapshot.spirit is None else snapshot.spirit,
                0,
                spirit_max,
            )),
            soul=round_resource(clamp(
                soul_max if snapshot.soul is None else snapshot.soul,
                0,
                soul_max,
            )),
            statuses=[self._status_from_snapshot(value) for value in snapshot.statuses],
            momentum=snapshot.momentum,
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
            skills=list(skills),
            passives=list(passives),
            cooldowns={str(k): max(0, int(v)) for k, v in snapshot.cooldowns.items()},
            inventory={str(k): max(0, int(v)) for k, v in snapshot.inventory.items()},
            inventory_owner_id=str(snapshot.inventory_owner_id),
            auto_medicine=snapshot.auto_medicine,
            medicine_threshold=clamp(snapshot.medicine_threshold, 0, 1),
            medicine_multiplier=max(0.0, float(snapshot.medicine_multiplier)),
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
            dna=str(snapshot.dna or ""),
            bloodline_disabled=bool(snapshot.bloodline_disabled),
            growth_base=copy.deepcopy(dict(snapshot.growth_base or {})),
            growth_amplifier=float(snapshot.growth_amplifier or 1.0),
            five_elements=self._normalize_five_elements(snapshot.five_elements),
            derivation_base=derivation_base,
            derivation_rules=derivation_rules,
            fixed_damage_rules=fixed_damage_rules,
            bloodline_percentages=bloodline_percentages,
            bloodline_awaken_percentages=bloodline_awaken_percentages,
            ignore_shield=ignore_shield,
            target_priority=target_priority,
            growth_attributes=self._growth_attributes,
        )
        self._sync_derived_attack(fighter)
        fighter.shield = round_resource(clamp(snapshot.shield, 0, fighter.shield_max))
        fighter.initial_resources = {
            "health": fighter.health, "soul": fighter.soul,
            "spirit": fighter.spirit, "shield": fighter.shield,
        }
        fighter.initial_max = {
            "health": fighter.health_max, "soul": fighter.soul_max,
            "spirit": fighter.spirit_max, "shield": fighter.shield_max,
        }
        return fighter

    @staticmethod
    def _collect_fixed_damage_rules(
        techniques: tuple[Mapping[str, Any], ...],
    ) -> tuple[FixedDamageRule, ...]:
        rules: list[FixedDamageRule] = []
        for instance in techniques:
            for raw in instance.get("效果") or ():
                if not isinstance(raw, Mapping) or raw.get("能力") != "固定增伤":
                    continue
                rules.append(FixedDamageRule.from_definition(raw))
        return tuple(rules)

    @staticmethod
    def _collect_percentage_bonuses(
        techniques: tuple[Mapping[str, Any], ...],
    ) -> tuple[tuple[str, float], ...]:
        rows: list[tuple[str, float]] = []
        for instance in techniques:
            for raw in instance.get("效果") or ():
                if isinstance(raw, Mapping) and raw.get("能力") == "百分比加成":
                    rows.append(
                        (
                            str(raw.get("属性") or ""),
                            float(raw.get("百分比", 0.0) or 0.0),
                        )
                    )
        return tuple(rows)

    def _apply_percentage_bonuses(
        self,
        attributes: dict[str, float],
        growth_base: Mapping[str, float],
        base_percentages: Mapping[str, float],
        bonuses: tuple[tuple[str, float], ...],
    ) -> None:
        """装配期百分比：基础乘成长值，速度乘基础速度，非基础按百分点。

        双份公式见 文档/设计/角色与成长.md 第八节。
        运行时最终值统一由 models.Fighter.value 调 attribute_pipeline；
        这里只处理构筑卡进入快照前的装配期百分比。
        """
        for name, percent in bonuses:
            if not name or not percent:
                continue
            if name in {"攻击", "神识"}:
                raise ValueError("攻击/神识是派生属性,不能写百分比加成")
            if name in self._growth_attributes:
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
            for raw in instance.get("效果") or ()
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
            for raw in instance.get("效果") or ():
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
            health=max(0.0, fighter.health),
            spirit=max(0.0, fighter.spirit),
            soul=max(0.0, fighter.soul),
            soul_max=fighter.soul_max,
            shield=max(0.0, fighter.shield),
            shield_max=fighter.shield_max,
            initial_resources=fighter.initial_resources,
            initial_max=fighter.initial_max,
            health_max=fighter.health_max,
            spirit_max=fighter.spirit_max,
            effective_speed=fighter.value("速度", 100),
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

    def _normalize_five_elements(self, value: RuntimeFormation) -> dict[str, float]:
        allowed = self._root_elements
        result = {str(key): float(amount) for key, amount in dict(value or {}).items()}
        if set(result) != allowed:
            raise ValueError(
                "参战者五行根性必须完整包含" + ",".join(self._root_names)
            )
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
            percentage_modifiers=dict(status.percentage_modifiers),
            is_control=status.is_control,
            control_type=status.control_type,
            repeat_mode=status.repeat_mode,
            stack_scope=status.stack_scope,
            allow_cross_build=status.allow_cross_build,
        )

    def _advance_timeline(self, context: BattleContext, elapsed: float) -> None:
        """所有人按同一段时间推进；正延后先吃掉时间，再推进行动条。"""

        for fighter in context.fighters:
            if not fighter.alive or not fighter.can_act:
                continue
            rate = self._action_efficiency(fighter)
            remaining = elapsed
            delay = context.action_delay.get(fighter.id, 0.0)
            if delay > 0:
                spent = min(delay, remaining * rate)
                delay -= spent
                remaining -= spent / rate
                context.action_delay[fighter.id] = delay
            progress = context.action_progress.get(fighter.id, 0.0) + rate * remaining
            context.action_progress[fighter.id] = min(progress, 1.0)

    def _queue_candidates(
        self, context: BattleContext
    ) -> list[tuple[float, float, int, int, Fighter]]:
        """把当前可行动者按「还剩多久出手」排好序，供调度与前瞻共用。

        排序键与调度一致：`(剩余时间, 速度降序, 阵营, 队内位次)`。剩余时间越小越先动；
        就绪后仍需偿还推条债，拉条只改进度不额外攒行动。
        """

        candidates: list[tuple[float, float, int, int, Fighter]] = []
        for fighter in context.fighters:
            if not fighter.alive or not fighter.can_act:
                continue
            rate = self._action_efficiency(fighter)
            progress = context.action_progress.get(fighter.id, 0.0)
            delay = context.action_delay.get(fighter.id, 0.0)
            wait = (max(0.0, delay) + max(0.0, 1.0 - progress)) / rate
            candidates.append(
                (
                    max(0.0, wait),
                    -rate,
                    fighter.side,
                    context.fighter_order.get(fighter.id, 0),
                    fighter,
                )
            )
        candidates.sort(key=lambda value: value[:-1])
        return candidates

    def _next_actor(self, context: BattleContext) -> Fighter | None:
        """单步调度：只选下一位行动者，行动结束后重新按当前速度算。"""

        candidates = self._queue_candidates(context)
        if not candidates:
            return None
        actor = candidates[0][-1]
        self._advance_timeline(context, candidates[0][0])
        # 一次行动结束就回到 0：星铁式下一次行动重新按当前速度排队。
        context.action_progress[actor.id] = 0.0
        return actor

    def _queue_order(self, context: BattleContext, limit: int) -> list[dict[str, Any]]:
        """前瞻队列：当前行动者进度已归零后，接下来谁先谁后。

        只读 `context` 的进度/延后状态、**不推进时间轴、不归零**，所以可安全地在行动
        开始前取「下一队列」快照。每项带 `id` 与 `wait`（相对剩余时间，越小越先动），
        前端用它排竖行动条。
        """

        candidates = self._queue_candidates(context)
        return [
            {"id": fighter.id, "wait": max(0.0, wait)}
            for wait, _rate, _side, _order, fighter in candidates[:limit]
        ]

    def _action_efficiency(self, fighter: Fighter) -> float:
        """行动效率 = 属性表限定后的速度 ÷ 标准速度。"""

        return fighter.value("速度", 100) / float(self.catalog.action_rules["标准速度"])

    def _technique_rules(
        self,
        techniques: tuple[Mapping[str, Any], ...],
        attributes: dict[str, float],
    ) -> tuple[tuple[Skill, ...], tuple[Skill, ...], tuple[DerivationRule, ...]]:
        skills, passives = [], []
        overflow_rules: list[DerivationRule] = []
        for instance in sorted(
            techniques, key=lambda value: int(value.get("出生序号", 0))
        ):
            for index, raw in enumerate(instance.get("效果") or ()):
                if raw.get("能力") == "固定属性加成":
                    continue
                node = dict(raw)
                node_type = str(node.get("类型") or "")
                if is_active_node_type(node_type):
                    self._assemble_active_skill(
                        instance, index, node, attributes, skills, passives
                    )
                    continue
                if is_reactive_node_type(node_type):
                    self._assemble_passive_skill(
                        instance, index, node, attributes, skills, passives
                    )
                    continue
                # 剩下的都是「能力」字段的原子/根能力（固定增伤、属性溢出转化等），
                # 走原 parse_node 执行器分发。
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
                    raise ValueError(f"战斗核心未实现装配执行器:{executor }")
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
        source_name = str(instance.get("名称") or "能力")
        source_id = str(instance.get("编号") or source_name)
        node_type = str(node.get("类型") or "")
        _type_axis, extreme = split_node_type(node_type)
        # 应对功法（带应对/应式监听节点）不抢行动位，只由触发技能施放。
        has_reactive = any(
            isinstance(item, Mapping) and is_reactive_node_type(item.get("类型"))
            for item in (instance.get("效果") or ())
        )
        skills.append(
            Skill(
                key=f"{instance .get ('实例',source_name )}:{index }",
                name=source_name,
                born_order=int(instance.get("出生序号", 0)),
                release_order=int(node.get("释放顺序", index + 1)),
                source_id=source_id,
                source_category=str(instance.get("来源类别") or "功法"),
                build_instance=str(instance.get("实例") or ""),
                ability_order=index,
                multiplier=float(instance.get("威力倍率", 1)),
                spirit_cost=max(0.0, float(node.get("精神消耗", 0))),
                per_target_spirit_cost=max(
                    0.0, float(node.get("每目标精神消耗", 0))
                ),
                group_target_count=max(1, int(node.get("群体目标数", 1))),
                cooldown_actions=max(0, int(node.get("冷却行动", 0))),
                response_id=max(0, int(node.get("响应ID", 0) or 0)),
                extreme=extreme == "极",
                effects=tuple(copy_definition(node.get("效果") or ())),
                tags=tuple(str(value) for value in node.get("标签") or ()),
                costs=tuple(copy_definition(node.get("额外代价") or ())),
                use_limit=max(0, int(node.get("使用次数", 0))),
                cooldown_group=str(node.get("共享冷却") or ""),
                polling=not has_reactive,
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
        """装配一条被动监听。壳已废：`node` 就是带 `类型` 的监听事件节点。"""

        del attributes, skills
        source_name = str(instance.get("名称") or "能力")
        source_id = str(instance.get("编号") or source_name)
        born_order = int(instance.get("出生序号", 0))
        passives.append(
            {
                "监听键": f"{source_name }:{index }",
                "威力倍率": float(instance.get("威力倍率", 1.0)),
                "来源能力": str(source_name),
                "结算顺序": int(node.get("结算顺序", 1)),
                "装配位序": born_order,
                "物品编号": source_id,
                "来源类别": str(instance.get("来源类别") or "功法"),
                "构筑实例": str(instance.get("实例") or ""),
                "属性构成": copy_definition(
                    dict(
                        node.get("属性构成")
                        or instance.get("属性构成")
                        or {"无相": 100}
                    )
                ),
                "能力序号": index,
                "效果序号": 0,
                "词条": copy_definition(dict(instance.get("词条") or {})),
                "节点": copy_definition(dict(node)),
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
        """重建派生：先撤旧血脉加成，再按气血/神魂较低者取觉醒倍率。

        双份公式：
            觉醒比例 = min(气血比例, 神魂比例)
            普通血脉百分比 × 1
            可觉醒血脉百分比 × 觉醒倍率 A
        对应 文档/设计/角色与成长.md 第八节和 文档/架构/槽与派生边界.md 第六节。
        """
        # 先撤掉上一轮血脉加成，再按当前气血/神魂重新取觉醒档。
        for key, value in tuple(actor.bloodline_applied.items()):
            if key in actor.attributes:
                actor.attributes[key] = float(actor.attributes[key]) - float(value)
        actor.bloodline_applied.clear()

        factor = 1.0
        if (
            actor.bloodline_percentages
            and self._bloodline is not None
            and actor.dna
            and not actor.bloodline_disabled
        ):
            hp_limit = max(1.0, float(actor.value("血气上限", 0.0)))
            soul_limit = max(1.0, float(actor.value("神魂上限", 0.0)))
            factor = float(
                self._bloodline.awaken(
                    actor.dna,
                    float(actor.health) / hp_limit * 100.0,
                    float(actor.soul) / soul_limit * 100.0,
                )
            )

        base_attributes = self._base_attributes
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

        # 普通百分比恒 1 倍；可觉醒部分由统一公式补 (A - 1) 倍。
        combined_percentages = dict(actor.bloodline_percentages)
        for key, value in actor.bloodline_awaken_percentages.items():
            combined_percentages[key] = awaken_percentage(
                combined_percentages.get(key, 0.0), value, factor
            )
        add_percentages(combined_percentages, 1.0)

        rules = actor.derivation_rules or _core_rules(
            actor.attack_ratio, actor.soul_ratio
        )
        values = dict(actor.derivation_base) or {
            "力量": float(actor.attributes.get("力量", 0.0))
        }
        for key in tuple(values):
            # 派生规则自行读取溢出区间，输入必须保留封顶前的属性。
            current = actor.value(key, apply_limit=False)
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
                        "事件类型": (ACTION_START,),
                        "结果": {"属性变化": changed},
                    }
                )
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)

    @staticmethod
    def _set_skill_cooldown(fighter: Fighter, key: str, value: int) -> None:
        fighter.cooldowns[key] = max(0, int(value))
        fighter.cooldown_versions[key] = fighter.cooldown_versions.get(key, 0) + 1

    def _tick_cooldowns(self, context: BattleContext, fighter: Fighter,
                        eligible: Mapping[str, tuple[int, int]] | None = None) -> None:
        decrement = int(self.catalog.action_rules["技能冷却"]["推进"]["每次减少"])
        if eligible is None:
            eligible = {key: (value, fighter.cooldown_versions.get(key, 0))
                        for key, value in fighter.cooldowns.items() if value > 0}
        for key, (before, version) in eligible.items():
            if (fighter.cooldowns.get(key, 0) != before
                    or fighter.cooldown_versions.get(key, 0) != version):
                continue
            after = max(0, before - decrement)
            self._set_skill_cooldown(fighter, key, after)
            tick_version = fighter.cooldown_versions[key]
            skill = self._skill_by_key(fighter, key)
            context.event(
                SKILL_COOLDOWN_CHANGED, fighter, fighter,
                f"{skill.name if skill else key}冷却推进", after - before,
                values={"技能": skill.name if skill else key, "技能键": key,
                        "变化前数值": before, "变化后数值": after},
            )
            if (before > 0 and after == 0 and fighter.cooldowns.get(key, 0) == 0
                    and fighter.cooldown_versions.get(key, 0) == tick_version):
                context.event(SKILL_COOLDOWN_READY, fighter, fighter,
                    f"{skill.name if skill else key}冷却完成",
                    values={"技能": skill.name if skill else key, "技能键": key})

    def _skill_spirit_cost(self, actor: Fighter, skill: Skill) -> float:
        base = skill.spirit_cost + skill.per_target_spirit_cost * max(
            1, skill.group_target_count
        )
        return max(0.0, base * max(0.0, 1 - self._percent(actor, "精神消耗修正")))

    def _begin_skill(
        self, context: BattleContext, actor: Fighter, target: Fighter, skill: Skill, *,
        triggered: bool, ignore_cost: bool = False, ignore_cooldown: bool = False,
    ) -> bool:
        """合法发动：检查目标、支付代价，然后一次性提交计数/冷却/主动游标。"""
        if not self._skill_cast_allowed(context, actor, skill,
            ignore_cost=ignore_cost, ignore_cooldown=ignore_cooldown):
            return False
        if not self._skill_has_targets(context, actor, target, skill):
            return False
        cost = self._skill_spirit_cost(actor, skill)
        snapshot = self._transaction_snapshot(context) if not ignore_cost and (cost > 0 or skill.costs) else None
        if not self._pay_skill_costs(context, actor, target, skill, cost, snapshot, ignore_cost=ignore_cost):
            return False
        skill.uses += 1
        if not ignore_cooldown:
            self._apply_skill_cooldown(actor, skill, self._skill_cooldown(actor, skill))
        if not triggered:
            self._advance_skill_cursor(actor, skill)
        return True

    def _cast_skill(
        self, context: BattleContext, actor: Fighter, target: Fighter, skill: Skill, *,
        triggered: bool = False, ignore_cost: bool = False, ignore_cooldown: bool = False,
        multiplier: float = 1.0, pre_paid: bool = False,
        paid_spirit_cost: float | None = None, pre_frame: EventFrame | None = None,
        target_anchor: tuple[str, int] | None = None,
    ) -> bool:
        """发动与结算分离；合法发动之后取消或失效均不退款、不撤计数、不补普攻。"""
        if not context.chain_active:
            with self.root_chain(context):
                return self._cast_skill(context, actor, target, skill, triggered=triggered,
                    ignore_cost=ignore_cost, ignore_cooldown=ignore_cooldown, multiplier=multiplier,
                    pre_paid=pre_paid, paid_spirit_cost=paid_spirit_cost,
                    pre_frame=pre_frame, target_anchor=target_anchor)
        if skill is None:
            return False
        cost = self._skill_spirit_cost(actor, skill) if paid_spirit_cost is None else paid_spirit_cost
        anchor = target_anchor or (target.id, target.side)
        if not pre_paid:
            if not actor.alive or skill.disabled or (skill.use_limit and skill.uses >= skill.use_limit):
                return False
            if self._skill_cast_refused(context, actor, target, skill, cost,
                ignore_cost=ignore_cost, ignore_cooldown=ignore_cooldown):
                return False
            if not self._begin_skill(context, actor, target, skill, triggered=triggered,
                ignore_cost=ignore_cost, ignore_cooldown=ignore_cooldown):
                return False
        frame = self._announce_skill_cast(context, actor, target, skill, cost,
            triggered=triggered, kind=SKILL_BEFORE, frame_override=pre_frame)
        target = frame.target
        if target.id != anchor[0]:
            anchor = (target.id, target.side)
        interrupted = bool(pre_paid and context.action_intent and context.action_intent.cancelled)
        reason = ("被取消" if frame.cancelled else "被打断" if interrupted else
            "来源已死亡或退场" if not actor.alive else
            "行动限制" if self._action_restricted(context, actor, "技能") else
            "技能已禁用" if skill.disabled else "")
        previous_anchor = context.current_target_anchor
        context.current_target_anchor = anchor
        try:
            if not reason and not self._skill_has_targets(context, actor, target, skill):
                reason = "无合法目标"
            if reason:
                self._skill_cast_failed(context, actor, target, skill, reason, tags=skill.tags)
                return False
            success = self._run_skill_effects(context, actor, target, skill, multiplier)
        finally:
            context.current_target_anchor = previous_anchor
        previous_skill = actor.current_skill
        actor.current_skill = skill.key
        try:
            self._announce_skill_cast(context, actor, target, skill, cost,
                triggered=triggered, kind=SKILL_AFTER)
        finally:
            actor.current_skill = previous_skill
        return success

    def _skill_has_targets(self, context: BattleContext, actor: Fighter,
                           target: Fighter, skill: Skill) -> bool:
        """只读目标预检；不预判命中/抵抗/满值效果，不消费随机序列。"""
        rng_state = context.rng.getstate()
        previous = (actor.current_skill, context.current_ability,
            context.current_build_instance, context.current_element_composition)
        actor.current_skill, context.current_ability = skill.key, skill.name
        context.current_build_instance = skill.build_instance
        context.current_element_composition = skill.element_composition

        def conditions_allow(conditions, destination):
            return not conditions or not self._listener_conditions_deterministic(conditions) or self._conditions_allow(
                context, actor, destination, conditions, 0, {}, ())

        def visit(node, destination):
            if not isinstance(node, Mapping):
                return False
            executor = self.catalog.parse_node(node).executor
            if executor == "条件执行":
                conditions = node.get("条件") or ()
                if not self._listener_conditions_deterministic(conditions):
                    return any(visit(child, destination) for key in ("成立效果", "不成立效果") for child in node.get(key) or ())
                key = "成立效果" if conditions_allow(conditions, destination) else "不成立效果"
                return any(visit(child, destination) for child in node.get(key) or ())
            if executor == "随机执行":
                return int(node.get("抽取数量", 1)) > 0 and any(visit(child, destination) for child in node.get("选项") or ())
            if executor in {"顺序执行", "重复执行", "事务执行", "尝试执行", "遍历目标"}:
                if executor == "重复执行" and self._resolve_value(context, node.get("次数", 1), actor, destination) <= 0:
                    return False
                if executor == "遍历目标":
                    return any(visit(child, chosen) for chosen in self._select_targets(context, actor, destination, node.get("目标"))
                        for child in node.get("效果") or ())
                keys = ("尝试效果", "失败效果") if executor == "尝试执行" else ("效果",)
                return any(visit(child, destination) for key in keys for child in node.get(key) or ())
            branches = node.get("目标分支")
            if branches is not None:
                if not isinstance(branches, Mapping):
                    raise ValueError("目标分支必须是对象")
                entries = branches.get("分支", ())
                return any(conditions_allow(branch.get("条件") or (), destination)
                    and self._select_targets(context, actor, destination, branch.get("目标")) for branch in entries)
            fields = self.catalog.abilities[node["能力"]].get("字段") or {}
            if "目标" in fields or "目标" in node:
                return bool(self._select_targets(context, actor, destination, node.get("目标")))
            return True

        try:
            return any(visit(node, target) for node in skill.effects)
        finally:
            context.rng.setstate(rng_state)
            (actor.current_skill, context.current_ability,
                context.current_build_instance, context.current_element_composition) = previous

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
            or not actor.alive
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
            kind=SKILL_FAILED,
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
        frame_override: EventFrame | None = None,
    ) -> EventFrame:
        """播报一次施放事件，返回事件帧。「施放前」与「施放后」同构，只有 kind 不同，
        所以载荷只写一份——两处各写一份时，改了一个必忘另一个。
        """

        return self._dispatch_event(
            context,
            kind=kind,
            frame_override=frame_override,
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

        if not context.chain_active:
            with self.root_chain(context):
                return self._run_skill_effects(context, actor, target, skill, multiplier)
        previous_skill = actor.current_skill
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
            actor.current_skill = previous_skill
            context.current_ability = previous_ability
            context.current_build_instance = previous_instance
            context.current_element_composition = previous_composition
        return success

    def _skill_cooldown(self, actor: Fighter, skill: Skill) -> int:
        """这门技能本次要落的冷却行动数（已按冷却缩减与余数处理折算）。"""

        reduction = self._percent(actor, "冷却缩减")
        raw_cooldown = skill.cooldown_actions * (1 - reduction)
        nearest = round(raw_cooldown)
        if math.isclose(raw_cooldown, nearest, rel_tol=0, abs_tol=1e-12):
            raw_cooldown = nearest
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
        self._set_skill_cooldown(actor, skill.key, cooldown)
        if skill.cooldown_group:
            for other in actor.skills:
                if other.cooldown_group == skill.cooldown_group:
                    self._set_skill_cooldown(actor, other.key, max(
                        actor.cooldowns.get(other.key, 0), cooldown))

    def _basic_attack(
        self, context: BattleContext, source: Fighter, target: Fighter, *,
        pre_frame: EventFrame | None = None, target_anchor: tuple[str, int] | None = None,
    ) -> bool:
        if not context.chain_active:
            with self.root_chain(context):
                return self._basic_attack(context, source, target,
                    pre_frame=pre_frame, target_anchor=target_anchor)
        if not source.alive or not target.alive or self._action_restricted(context, source, "普通攻击"):
            return False
        context.begin_result_batch(
            f"普攻:{context.action_number}:{source.id}:{target.id}"
        )
        try:
            frame = self._dispatch_event(
                context,
                kind=NORMAL_ATTACK_BEFORE,
                frame_override=pre_frame,
                source=source,
                target=target,
                values={"行动类型": "普通攻击"},
                tags=("普通攻击",),
            )
            if frame.cancelled or (pre_frame is not None and context.action_intent
                and context.action_intent.cancelled):
                return False
            target = frame.target
            if not source.alive or not target.alive or self._action_restricted(context, source, "普通攻击"):
                return False
            if target_anchor and target.id == target_anchor[0] and target.side != target_anchor[1]:
                return False
            power = 1.0
            applied = self._deal_attack(
                context, source, target, power, "普通攻击", tags=("普通攻击",),
                power_attribute="普通攻击威力",
            )
            self._dispatch_event(
                context,
                kind=NORMAL_ATTACK_AFTER,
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

    def _status_from_snapshot(self, value: Mapping[str, Any]) -> StatusState:
        definition = copy_definition(dict(value))
        self._normalize_control_status(definition)
        return StatusState.from_dict(definition)

    def _control_definition(self, status: StatusState) -> Mapping[str, Any]:
        return self.catalog.action_rules.get("公共控制", {}).get(
            status.control_type, {}
        )

    def _apply_control_intent(self, context: BattleContext, actor: Fighter, intent: ActionIntent) -> None:
        definitions = [self._control_definition(s) for s in actor.statuses]
        forced = [d for d in definitions if d.get("强制行动")]
        if not forced:
            return
        definition = max(forced, key=lambda d: int(d.get("优先级", 0)))
        candidates = self._select_targets(context, actor, actor, {
            "能力": "选择目标", "范围": definition["目标范围"],
            "排除自身": True, "选择全部": True,
        })
        intent.action = str(definition["强制行动"])
        intent.skill_key = ""
        if not candidates:
            intent.cancelled = True
            return
        intent.target_combatant_id = context.rng.choice(candidates).id

    def _remove_damage_woken_controls(
        self, context: BattleContext, source: Fighter, target: Fighter, amount: float
    ) -> None:
        if amount <= 0:
            return
        for status in tuple(target.statuses):
            if not self._control_definition(status).get("受伤解除"):
                continue
            target.statuses.remove(status)
            self._sync_derived_attack(target)
            self._mark_listeners_dirty_for_status(context, status)
            self._dispatch_event(context, kind=STATUS_REMOVED, source=source, target=target,
                                 values={"状态": status.name, "状态层数": status.stacks,
                                         "原因": "受伤解除"})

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
        power_attribute: str = "",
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
            can_lifesteal=can_lifesteal,
            power_attribute=power_attribute,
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
                power_attribute=power_attribute,
            )
        return resolution.actual_damage

    def _report_defeat(
        self,
        context: BattleContext,
        *,
        source: Fighter,
        target: Fighter,
        amount: float,
        values: Mapping[str, Any],
        tags: tuple[str, ...],
        was_alive: bool,
    ) -> bool:
        """单位由生转死时的唯一结算口：播报、清自己留下的时长、记击杀。

        普通伤害与阵法冲击都走这一份；否则「被阵法打死」既不算死也不算击杀，
        死亡监听与阵法检测都会漏。
        """

        if not was_alive or target.alive or target.id in context.dead_reported:
            return False
        context.dead_reported.add(target.id)
        context.deaths_by_fighter[target.id] = context.deaths_by_fighter.get(target.id, 0) + 1
        target.spirit = 0
        self._dispatch_event(
            context,
            kind=DEATH_AFTER,
            source=source,
            target=target,
            amount=amount,
            values=values,
            tags=tags,
        )
        self._remove_source_lifetimes(context, target)
        if not target.alive:
            if source.side != target.side:
                context.kills_by_side[source.side] = context.kills_by_side.get(source.side, 0) + 1
            self._dispatch_event(
                context,
                kind=KILL_AFTER,
                source=source,
                target=target,
                amount=amount,
                values=values,
                tags=tags,
            )
        return True

    def _apply_recovery_medicine(
        self,
        context: BattleContext,
        fighter: Fighter,
        medicine: "CombatMedicineSpec",
        recovery: list[dict[str, Any]],
    ) -> None:
        for resource, percent in medicine.recovery_percentages.items():
            before, maximum = self._resource_values(fighter, resource)
            settlements = []
            self._execute_mechanism(context, fighter, fighter, {
                "能力": "恢复资源",
                # 丹药没有五行构成。
                "属性构成": {},
                "目标": {"能力": "选择目标", "范围": "自身"},
                "资源": resource,
                "数值": maximum * percent / 100.0,
            }, settlements_out=settlements)
            if settlements:
                for settlement in settlements:
                    recovery.append({
                        **settlement["结果"],
                        "目标": settlement["目标"],
                        "恢复比例": percent,
                    })
            else:
                recovery.append({
                    "资源": resource,
                    "目标": fighter.id,
                    "恢复比例": percent,
                    "变化前数值": before,
                    "变化后数值": before,
                    "实际数值": 0.0,
                })

    def _advance_lifecycles(self, context: BattleContext, actor: Fighter) -> None:
        kept_injuries = []
        for injury in actor.injuries:
            if injury.duration_unit == "状态承受者行动":
                injury.remaining_actions -= 1
            if injury.remaining_actions > 0 or injury.duration_unit == "整场战斗":
                kept_injuries.append(injury)
        actor.injuries = kept_injuries
        # 只推进进入本轮扣时前已有的状态；回调中新加的状态从下一轮开始计时。
        for status in tuple(actor.statuses):
            if not any(item is status for item in actor.statuses):
                continue
            if status.duration_unit == "状态承受者行动":
                status.remaining_turns -= 1
            if status.remaining_turns > 0 or status.duration_unit == "整场战斗":
                continue
            actor.statuses.remove(status)
            self._sync_derived_attack(actor)
            self._mark_listeners_dirty_for_status(context, status)
            context.event(
                STATUS_REMOVED,
                actor,
                actor,
                f"{status .name }消散",
                values={"状态": status.name, "状态层数": status.stacks, "原因": "到期"},
            )
        self._sync_derived_attack(actor)

    def _healing_blocked(self, fighter: Fighter, resource: str = "血气") -> bool:
        return any(resource in self._control_definition(status).get("禁止恢复资源", ())
                   for status in fighter.statuses)

    def _medicine_recovery_preview(
        self, fighter: Fighter, medicine: "CombatMedicineSpec"
    ) -> dict[str, tuple[float, float]]:
        """逐项预估实际恢复与溢出，不触发监听或消耗随机数。"""
        preview = {}
        for resource, percent in medicine.recovery_percentages.items():
            if self._healing_blocked(fighter, resource):
                continue
            current, maximum = self._resource_values(fighter, resource)
            definition = self._resource_definition(resource)
            amount = maximum * (percent * fighter.medicine_multiplier) / 100.0
            amount *= self._recovery_multiplier(fighter, definition, "加成属性", "卡牌加成属性")
            amount = round_resource(
                max(0.0, amount) * self._recovery_multiplier(fighter, definition, "受疗加成属性")
            )
            applied = min(round_resource(max(0.0, maximum - current)), amount)
            preview[resource] = (applied, amount - applied)
        return preview

    def _use_medicine(self, context: BattleContext, fighter: Fighter) -> None:
        if not context.chain_active:
            with self.root_chain(context):
                self._use_medicine(context, fighter)
            return
        if not fighter.auto_medicine:
            return
        resources = ("血气", "精神", "神魂")
        while True:
            if not fighter.alive or self._action_restricted(context, fighter, "使用丹药"):
                break
            below = []
            for resource in resources:
                current, maximum = self._resource_values(fighter, resource)
                if maximum > 0 and current / maximum < fighter.medicine_threshold:
                    below.append((current / maximum, resource))
            if not below:
                break
            candidates = []
            for item_id, quantity in fighter.inventory.items():
                medicine = context.medicine_definitions.get(item_id)
                if quantity <= 0 or medicine is None:
                    continue
                preview = self._medicine_recovery_preview(fighter, medicine)
                eligible = [
                    deficit for deficit in below
                    if preview.get(deficit[1], (0.0, 0.0))[0] > 0
                ]
                if not eligible:
                    continue
                # 先选能实际恢复的最低比例资源，再对比整颗丹的溢出与恢复量。
                candidates.append((
                    min(eligible),
                    round_resource(sum(waste for _, waste in preview.values())),
                    -round_resource(sum(applied for applied, _ in preview.values())),
                    medicine.grade_order, medicine.medicine_id, item_id,
                ))
            if not candidates:
                break
            *_, item_id = min(candidates)
            definition = context.medicine_definitions[item_id]
            medicine = replace(
                definition,
                recovery_percentages={
                    resource: percent * fighter.medicine_multiplier
                    for resource, percent in definition.recovery_percentages.items()
                },
            )
            recovery: list[dict[str, Any]] = []
            fighter.inventory[item_id] -= 1
            fighter.consumed_items[item_id] = fighter.consumed_items.get(item_id, 0) + 1
            chain = ResponseChain(context.rng, root_id=context.current_root_chain_id, window="主动")
            self._register_chain(context, chain)
            context.event(PILL_BEFORE, fighter, fighter, f"{fighter.name}服用丹药",
                          values={"链窗口": chain.window, "链窗口编号": chain.window_id, "链节": 1}, dispatch=False)
            context.begin_result_batch(
                f"服丹:{context.action_number}:{fighter.id}:{item_id}"
            )
            use_entry = ResponseEntry(
                entry_id=f"服丹:{context.action_number}:{fighter.id}:{item_id}",
                owner_id=fighter.id,
                response_id=90000,
                name="服用丹药",
                available=lambda: fighter.alive,
                resolve=lambda: self._apply_recovery_medicine(
                    context, fighter, medicine, recovery
                ),
            )
            chain.activate(use_entry)
            previous_response_id = context.current_response_id
            previous_response_entry = context.current_response_entry
            context.current_response_id = 90000
            context.current_response_entry = use_entry.entry_id
            previous_chain = (context.current_chain, context.current_chain_state, context.current_chain_window)
            context.current_chain = chain
            context.current_chain_window = chain.window
            try:
                chain.resolve(before_link=lambda link: self._bind_chain_state(context, link))
            finally:
                (context.current_chain, context.current_chain_state, context.current_chain_window) = previous_chain
                context.current_response_id = previous_response_id
                context.current_response_entry = previous_response_entry
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)
            self._drain_result_windows(context)
            restored = round_resource(sum(row["实际数值"] for row in recovery))
            resources_used = tuple(dict.fromkeys(row["资源"] for row in recovery))
            context.event(
                PILL_AFTER,
                fighter,
                fighter,
                f"{fighter.name}服用丹药恢复{'与'.join(resources_used)}",
                restored,
                values={
                    "丹药编号": medicine.medicine_id,
                    "品级编号": medicine.grade_id,
                    "堆叠键": item_id,
                    "链窗口": chain.window,
                    "链窗口编号": chain.window_id,
                    "链节": 1,
                    "恢复明细": recovery,
                },
                tags=("丹药", "恢复", *resources_used),
            )
            if restored <= 0:
                break
