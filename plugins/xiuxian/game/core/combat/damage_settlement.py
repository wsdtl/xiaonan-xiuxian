"""伤害时序：判定窗口、承伤改写、资源写入与结算后反应。"""

from __future__ import annotations

from dataclasses import replace

from .damage import DamageEngine, DamageRequest, DamageResolution, damage_form_policy
from .events import (
    DAMAGE_BEFORE,
    DAMAGE_AFTER,
    DAMAGE_TAKEN,
    FATAL_DAMAGE,
    HIT_BEFORE,
    HIT_AFTER,
    DODGE_AFTER,
    CRIT_BEFORE,
    CRIT_AFTER,
    BLOCK_BEFORE,
    BLOCK_AFTER,
    SHIELD_ABSORBED,
    SHIELD_BROKEN,
)
from .models import BattleContext, Fighter


class DamageSettlement:
    """在战斗引擎提供的事件、随机判定与效果入口上编排伤害。"""

    def _prepare_damage_judgements(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        amount: float,
        *,
        damage_form: str,
        label: str,
        tags: tuple[str, ...],
        can_critical: bool,
        can_block: bool,
        effective_rule: str,
    ) -> tuple[tuple[str, ...], bool]:
        """伤害判定前的监听：命中、暴击、格挡三个前置窗口。

        只负责发事件和收敛标签/暴击开关，不碰伤害公式与资源。
        """

        judgement = self._dispatch_event(
            context,
            kind=HIT_BEFORE,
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
                kind=CRIT_BEFORE,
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
                kind=BLOCK_BEFORE,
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
        return tags, allow_critical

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
        can_lifesteal: bool = True,
        lifesteal_ratio: float = 0.0,
        bypass_shield: bool = False,
        element_multiplier: float = 1.0,
        damage_segment: str = "",
        damage_effect: str | None = None,
        power_attribute: str = "",
        skip_bonus: bool = False,
    ) -> DamageResolution:
        effective_rule = (
            "无视防御" if ignore_defense and defense_rule == "普通" else defense_rule
        )
        # 判定前窗口沿用含五行的输入数值；引擎仍以未乘五行的基数结算。
        judgement_amount = amount * element_multiplier
        tags, allow_critical = self._prepare_damage_judgements(
            context,
            source,
            target,
            judgement_amount,
            damage_form=damage_form,
            label=label,
            tags=tags,
            can_critical=can_critical,
            can_block=can_block,
            effective_rule=effective_rule,
        )
        damage = context.damage if context.damage is not None else self._default_damage
        resolution = damage.resolve(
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
                bypass_shield=bypass_shield,
                element_multiplier=element_multiplier,
                power_attribute=power_attribute,
                skip_bonus=skip_bonus,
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
                kind=DODGE_AFTER,
                source=source,
                target=target,
                values={**resolution.values(), **(element_facts or {})},
                tags=tags,
            )
            return resolution
        self._dispatch_event(
            context,
            kind=HIT_AFTER,
            source=source,
            target=target,
            amount=resolution.breakdown.limited,
            values={**resolution.values(), **(element_facts or {})},
            tags=tags,
        )
        recipient, resolution, target_was_alive, tags = self._resolve_damage_windows(
            context, damage, source, target, resolution, tags
        )
        damage.settle(resolution, recipient)
        self._apply_damage_after_events(
            context,
            source,
            recipient,
            resolution,
            target_was_alive=target_was_alive,
            tags=tags,
            damage_segment=damage_segment,
            damage_effect=damage_effect,
        )
        self._apply_damage_reactions(
            context,
            source,
            recipient,
            resolution,
            damage_form=damage_form,
            tags=tags,
            can_lifesteal=can_lifesteal,
            lifesteal_ratio=lifesteal_ratio,
            allow_reactions=allow_reactions,
        )
        return replace(resolution, target_combatant_id=recipient.id)

    def _resolve_damage_windows(
        self,
        context: BattleContext,
        damage: DamageEngine,
        source: Fighter,
        target: Fighter,
        resolution: DamageResolution,
        tags: tuple[str, ...],
    ) -> tuple[Fighter, DamageResolution, bool, tuple[str, ...]]:
        """伤害前与致命窗口可以改写承受者，按新承受者重算落地结果。"""

        pre = self._dispatch_event(
            context,
            kind=DAMAGE_BEFORE,
            source=source,
            target=target,
            amount=resolution.breakdown.limited,
            values={**resolution.values(), "当前数值": resolution.breakdown.limited},
            tags=tags,
        )
        tags = tuple(pre.tags)
        recipient = pre.target
        target_was_alive = recipient.alive
        resolution = damage.with_limited_damage(
            resolution, 0 if pre.cancelled else pre.amount, recipient
        )
        if resolution.defeated:
            fatal = self._dispatch_event(
                context,
                kind=FATAL_DAMAGE,
                source=source,
                target=recipient,
                amount=resolution.breakdown.limited,
                values={**resolution.values(), "当前数值": resolution.breakdown.limited},
                tags=tags,
            )
            recipient = fatal.target
            target_was_alive = recipient.alive
            resolution = damage.with_limited_damage(resolution, fatal.amount, recipient)
            if fatal.cancelled:
                keep_key = (
                    "保留神魂" if resolution.request.resource == "神魂" else "保留血气"
                )
                resolution = damage.with_minimum_resource(
                    resolution, float(fatal.facts.get(keep_key, 1))
                )
        return recipient, resolution, target_was_alive, tags

    def _apply_damage_after_events(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        resolution: DamageResolution,
        *,
        target_was_alive: bool,
        tags: tuple[str, ...],
        damage_segment: str,
        damage_effect: str | None = None,
    ) -> None:
        """伤害落地后的固定事件段：暴击/格挡/护盾、伤害后、场地、死亡。

        只消费已结算的 resolution，不重掷判定、不重算伤害；顺序固定为：
        暴击后 → 格挡后 → 护盾吸收后 → 造成伤害后 → 受到伤害后 →
        场地吸收 → 护盾破碎后 → 死亡上报。
        """

        values = resolution.values()
        values["伤害名称"] = resolution.request.label
        values["实际数值"] = resolution.actual_damage
        damage_record_index = len(context.events)
        if resolution.critical:
            self._dispatch_event(
                context,
                kind=CRIT_AFTER,
                source=source,
                target=target,
                amount=resolution.actual_damage,
                values=values,
                tags=tags,
            )
        if resolution.blocked:
            self._dispatch_event(
                context,
                kind=BLOCK_AFTER,
                source=source,
                target=target,
                amount=resolution.actual_damage,
                values=values,
                tags=tags,
            )
        if resolution.shield_damage > 0:
            self._dispatch_event(
                context,
                kind=SHIELD_ABSORBED,
                source=source,
                target=target,
                amount=resolution.shield_damage,
                values=values,
                tags=tags,
            )
        self._dispatch_event(
            context,
            kind=DAMAGE_AFTER,
            source=source,
            target=target,
            amount=resolution.actual_damage,
            values=values if damage_effect is None else {**values, "混合伤害编号": damage_effect},
            tags=tags,
            record_index=damage_record_index,
            damage_segment=damage_segment,
        )
        self._dispatch_event(
            context,
            kind=DAMAGE_TAKEN,
            source=source,
            target=target,
            amount=resolution.actual_damage,
            values=values,
            tags=tags,
        )
        # 打醒了才醒：先让这一下完整结算完（伤害、受伤后监听都按「还睡着」算），
        # 再解除睡眠。反过来就是「挨打的一瞬间已经醒了」，睡眠等于少挨一刀。
        self._remove_damage_woken_controls(context, source, target, resolution.actual_damage)
        self._absorb_field_damage(context, source, target, resolution.actual_damage)
        if resolution.shield_broken:
            self._dispatch_event(
                context,
                kind=SHIELD_BROKEN,
                source=source,
                target=target,
                amount=resolution.shield_damage,
                values=values,
                tags=tags,
            )
        self._report_defeat(
            context,
            source=source,
            target=target,
            amount=resolution.actual_damage,
            values=values,
            tags=tags,
            was_alive=target_was_alive,
        )

    def _apply_damage_reactions(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        resolution: DamageResolution,
        *,
        damage_form: str,
        tags: tuple[str, ...],
        can_lifesteal: bool,
        lifesteal_ratio: float,
        allow_reactions: bool,
    ) -> None:
        """伤害落地后的吸血、反伤、反击。

        只读 resolution 与当前存活状态，不重掷命中/暴击/格挡；反伤仍走
        _apply_damage 的唯一伤害管线，反击仍走 _deal_attack。
        """

        policy = damage_form_policy(damage_form)
        if (can_lifesteal and policy.lifesteal and "派生伤害" not in tags
                and source is not target and source.alive):
            resource = resolution.request.resource
            dealt = resolution.soul_damage if resource == "神魂" else resolution.health_damage
            rate = (max(0.0, lifesteal_ratio)
                    + self._percent(source, "神魂吸血率" if resource == "神魂" else "吸血率")
                    + self._percent(source, "全能吸血率"))
            if dealt > 0 and rate > 0:
                self._ability_recover_resource(context, source, source, {
                    "目标": {"能力": "选择目标", "范围": "自身"},
                    "资源": resource, "数值": dealt * rate,
                }, 1.0)
        if (
            allow_reactions
            and policy.reflect
            and resolution.actual_damage > 0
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
