"""阵法复合机制。

不是原子能力目录的一部分：阵法目标、承载、溢出、崩解、检测和轮转成长属于固定战场机制。
阵法不进行动条，在行动结束后轮转。
引擎只负责在轮转时调用本模块。

双份来源：本注释 + 文档/设计/战斗规则总纲.md 第 19/25 条、
文档/架构/槽与派生边界.md；公式或目标顺序变更必须同时改两边。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from plugins.xiuxian.game.core.data import round_resource

from .contracts import CombatFormationResult
from .damage import DamageRequest
from .events import FORMATION_STRIKE, FORMATION_ROTATED, FORMATION_DEPLOYED
from .models import BattleContext, Fighter, PreparedFormation, RuntimeFormation

FORMATION_TARGET_POLICIES = ("残血", "最高攻击", "最高速度", "最低防御", "前排")


class FormationMechanism:
    """固定阵法机制；实例是 BattleEngine 的一部分，方法直接操作战场上下文。"""

    def _formation_base_cycle(self) -> int:
        """阵法轮转基准周期，读取 `时序.json -> 阵法轮转.基准周期`。

        各品级按传导缩放周期，阶段倍率参与实际轮转计算。
        """

        section = self.catalog.timing.get("阵法轮转") or {}
        return max(1, int(section.get("基准周期", 12)))

    def _formation_active(
        self, context: BattleContext, formation: RuntimeFormation
    ) -> bool:
        """阵基未崩，且主人单位（玩家+道侣）至少一人存活。"""

        if not formation.active:
            return False
        return not formation.definition.owner_group or any(
            value.alive for value in self._formation_members(context, formation)
        )

    @staticmethod
    def _formation_members(context: BattleContext, formation: RuntimeFormation) -> list[Fighter]:
        team = context.left_team if formation.side == 0 else context.right_team
        owner = formation.definition.owner_group
        if not owner:
            return team
        return [
            value for value in team
            if value.combat_group_id == owner and value.group_role == "主战者"
        ]

    def _formation_source(self, context: BattleContext, formation: RuntimeFormation) -> Fighter:
        members = self._formation_members(context, formation)
        anchor = context.left if formation.side == 0 else context.right
        return next((value for value in members if value.alive), members[0] if members else anchor)

    def _formation_detection_multiplier(
        self,
        context: BattleContext,
        formation: RuntimeFormation,
        detection: Mapping[str, Any],
    ) -> tuple[float, dict[str, Any]]:
        """按阵法冲击节点的检测参数计算本轮倍率。"""

        if not detection:
            return 1.0, {}
        side = formation.side
        own_team = self._formation_members(context, formation)
        source = self._formation_source(context, formation)
        enemy_team = context.right_team if side == 0 else context.left_team
        own_alive = [value for value in own_team if value.alive]
        enemy_alive = [value for value in enemy_team if value.alive]
        field = str(detection.get("字段") or "")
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
            value = context.kills_by_side.get(side, 0)
        elif field == "本场死亡数":
            value = sum(context.deaths_by_fighter.get(fighter.id, 0) for fighter in own_team)
        elif field == "当前回合数":
            value = max(1, context.action_number)
        elif field == "当前形态":
            value = 1 if source.form != "本相" else 0
        elif field == "双方等级差":
            enemy_level = max((value.level for value in enemy_team), default=source.level)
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
        step_match = re.search(
            r"每(?:损失|有|多|过|触发|剩)?\s*(\d+(?:\.\d+)?)",
            str(detection.get("关系") or ""),
        )
        step = float(step_match.group(1)) if step_match else 1.0
        units = max(0.0, float(value)) / max(1.0, step)
        multiplier = 1.0 + float(detection.get("系数") or 0) * units
        return multiplier, {
            "检测字段": field,
            "检测关系": str(detection.get("关系") or ""),
            "检测值": round(float(value), 3),
            "检测单位": round(units, 3),
            "检测倍率": round(multiplier, 4),
            "检测难度": str(detection.get("难度") or ""),
        }

    def _rotate_formations(self, context: BattleContext) -> None:
        """到期的阵法各轮转一次：先打敌方阵基，承载吸收后溢出到修士。"""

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
        for formation in sorted(
            due,
            key=lambda value: (
                value.definition.side,
                value.definition.position,
                value.definition.formation_id,
            ),
        ):
            # 逐座提交：前座冲击或响应可能使本座崩解，或使主人全灭。
            if not self._formation_active(context, formation):
                continue
            formation.next_rotation = (
                context.action_number + self._formation_interval(formation.definition)
            )
            formation.rotations += 1
            enemies = context.right_team if formation.side == 0 else context.left_team
            enemy_formations = [
                value
                for value in active
                if value.side != formation.side and self._formation_active(context, value)
            ]
            alive = [
                value for value in enemies if value.alive and value.counts_for_victory
            ]
            fighters = self._fighter_target_order(context, formation, alive)
            targets = [*enemy_formations, *fighters]
            if not targets:
                continue
            source = self._formation_source(context, formation)
            rotation = dict(formation.definition.rotation)
            layers = min(
                formation.rotations,
                max(1, int(rotation.get("最高层") or 1)),
            )
            detection_rule = rotation.get("检测") or {}
            detection, detection_values = self._formation_detection_multiplier(
                context, formation, detection_rule
            )
            context.formation_values = {
                "基础冲击": formation.definition.impact,
                "轮转层": float(layers),
                "每层增幅": float(rotation.get("每层增幅") or 0),
                "检测系数": float(detection_rule.get("系数") or 0),
                "检测单位": float(detection_values.get("检测单位", 0.0)),
                "检测倍率": float(detection),
            }
            damage_node = next(
                (
                    node
                    for node in formation.definition.abilities
                    if str(node.get("能力") or "") == "双资源伤害"
                ),
                None,
            )
            if damage_node is not None:
                impact = self._resolve_value(
                    context,
                    damage_node.get("数值"),
                    source,
                    targets[0] if isinstance(targets[0], Fighter) else source,
                )
            else:
                impact = float(formation.definition.impact)
            primary_count = (
                1 if enemy_formations else min(len(fighters), max(1, formation.definition.nodes))
            )
            impact = round_resource(impact)
            allocated = 0.0
            carry = 0.0
            impact_results: list[dict[str, Any]] = []
            for index, target in enumerate(targets):
                amount = carry
                if index < primary_count:
                    cumulative = round_resource(impact * (index + 1) / primary_count)
                    amount = round_resource(cumulative - allocated + carry)
                    allocated = cumulative
                carry = 0.0
                if amount <= 0:
                    continue
                fighter_target = target if isinstance(target, Fighter) else None
                was_alive = (
                    bool(fighter_target.alive) if fighter_target is not None else False
                )
                before_health = (
                    float(fighter_target.health) if fighter_target is not None else 0.0
                )
                before_soul = (
                    float(fighter_target.soul) if fighter_target is not None else 0.0
                )
                if isinstance(target, RuntimeFormation):
                    before_capacity = max(0.0, target.remaining_capacity)
                    take = min(amount, before_capacity)
                    target.remaining_capacity = round_resource(before_capacity - take)
                    if target.remaining_capacity <= 0:
                        target.collapsed = True
                else:
                    # 双资源同扣仍属于伤害落地：数值走 DamageEngine，资源由
                    # DamageEngine.settle 写回，阵法模块不再直接改 health/soul。
                    # 冲击值就是伤害值：两条命各扣这么多，归零就是死，扣不掉的浪费。
                    # 不拿较弱的那条去压缩整体伤害。
                    take = amount
                    if take > 0:
                        damage = (
                            context.damage
                            if context.damage is not None
                            else self._default_damage
                        )
                        for resource in ("血气", "神魂"):
                            resolution = damage.resolve(
                                DamageRequest(
                                    amount=take,
                                    label=f"{formation.definition.name}冲击",
                                    damage_form="双资源",
                                    defense_rule="真实",
                                    resource=resource,
                                    bypass_shield=True,
                                    can_miss=False,
                                    can_critical=False,
                                    can_block=False,
                                    tags=("阵法冲击", "双资源"),
                                ),
                                source=source,
                                target=target,
                                rng=context.rng,
                            )
                            damage.settle(resolution, target)
                carry = round_resource(amount - take)
                if take > 0:
                    impact_facts = {
                        "阵法编号": formation.definition.instance_id
                        or formation.definition.formation_id,
                        "阵法模板": formation.definition.formation_id,
                        "阵法名称": formation.definition.name,
                        "冲击目标": (
                            (target.definition.instance_id or target.definition.formation_id)
                            if isinstance(target, RuntimeFormation)
                            else target.id
                        ),
                        "冲击数值": take,
                        "实际数值": take,
                        **({
                            "伤害前血气": before_health,
                            "伤害后血气": float(fighter_target.health),
                            "伤害前神魂": before_soul,
                            "伤害后神魂": float(fighter_target.soul),
                        } if fighter_target is not None else {
                            "冲击前承载": before_capacity,
                            "冲击后承载": target.remaining_capacity,
                        }),
                        "是否命中阵法": isinstance(target, RuntimeFormation),
                        **detection_values,
                    }
                    context.event(
                        FORMATION_STRIKE,
                        source,
                        fighter_target if fighter_target is not None else self._formation_source(context, target),
                        f"{formation.definition.name}冲击",
                        values=impact_facts,
                    )
                    if fighter_target is not None:
                        self._report_defeat(
                            context,
                            source=source,
                            target=fighter_target,
                            amount=take,
                            values={"伤害形式": "直接"},
                            tags=("阵法冲击",),
                            was_alive=was_alive,
                        )
                        impact_results.append(
                            {
                                "能力": "阵法冲击",
                                "执行器": "阵法",
                                "来源": source.id,
                                "目标": fighter_target.id,
                                "事件类型": (FORMATION_STRIKE,),
                                "结果": {
                                    **impact_facts,
                                    "实际数值": take,
                                },
                            }
                        )
            if impact_results:
                context.pending_results.append(
                    {
                        "事件": (
                            "阵法冲击:"
                            + (
                                formation.definition.instance_id
                                or formation.definition.formation_id
                            )
                            + f":{context.action_number}"
                        ),
                        "事件类型": (FORMATION_STRIKE,),
                        "结果": impact_results,
                        **({"链根": context.current_root_chain_id}
                           if context.current_root_chain_id else {}),
                    }
                )
            context.event(
                FORMATION_ROTATED,
                source,
                context.right if formation.side == 0 else context.left,
                f"{formation.definition.name}完成第{formation.rotations}次轮转",
                values={
                    "阵法编号": formation.definition.instance_id
                    or formation.definition.formation_id,
                    "阵法模板": formation.definition.formation_id,
                    "阵法名称": formation.definition.name,
                    "方位": formation.definition.position,
                    "主人": formation.definition.owner_group,
                    "轮转次数": formation.rotations,
                },
            )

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
        raise ValueError(f"未知阵法目标策略:{policy }")

    def _formation_interval(self, definition: PreparedFormation) -> int:
        return math.ceil(self._formation_base_cycle() / definition.transmission)

    def build(self, definition: PreparedFormation) -> RuntimeFormation:
        interval = self._formation_interval(definition)
        return RuntimeFormation(definition, round_resource(definition.capacity), interval)

    def deploy(self, context: BattleContext) -> None:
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
                FORMATION_DEPLOYED,
                self._formation_source(context, formation),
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
                    "阵基承载": round_resource(formation.definition.capacity),
                    "阵眼冲击": formation.definition.impact,
                    "节点数量": formation.definition.nodes,
                },
            )

    @staticmethod
    def result(value: RuntimeFormation) -> CombatFormationResult:
        return CombatFormationResult(
            formation_id=value.definition.formation_id,
            instance_id=value.definition.instance_id or value.definition.formation_id,
            name=value.definition.name,
            grade=value.definition.grade,
            side=value.definition.side,
            position=value.definition.position,
            capacity=round_resource(value.definition.capacity),
            remaining_capacity=value.remaining_capacity,
            impact=round(value.definition.impact, 3),
            nodes=value.definition.nodes,
            rotations=value.rotations,
            collapsed=value.collapsed,
            owner_group=value.definition.owner_group,
        )
