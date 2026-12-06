"""目标选择：把目标规则和当前战场解析为本次效果使用的参战者。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .foundation import DEFAULT_TARGET_SCOPE
from .models import BattleContext, Fighter

#: 目标范围名 -> `_target_select` 里的分支名。
#: 这张表是**唯一出处**：`TARGET_SCOPES` 与作用域校验都从它派生，不许另抄一份。
TARGET_SCOPES: Mapping[str, str] = {
    "自身": "self",
    "当前目标": "current",
    "效果来源": "effect_source",
    "事件来源": "event_source",
    "事件承受者": "event_target",
    "行动者": "actor",
    "己方": "allies",
    "友方全体": "allies",
    "本编组": "own_group",
    "友方单位": "other_allies",
    "其他己方": "other_allies",
    "敌方": "enemies",
    "敌方全体": "enemies",
    "链式": "enemies",
    "全体": "everyone",
    "任意": "anyone",
    "关联对象": "related",
    "主人": "owner",
    "控制者": "controller",
    "本编组主战者": "group_leader",
}

#: 目标字段使用的原子能力名。`parse_node` 按 `能力` 取执行器，所以缺省 selector
#: 必须自带这个键，不能只写 `范围`。
TARGET_SELECTOR_ABILITY = "选择目标"


#: 范围名 -> 该范围的 selector 对象。**同一范围永远给同一个对象**：`parse_node` 按对象
#: 身份记忆化，简写范围（"自身"、"当前目标"…）每次现造一个字典就等于每次都缓存不中。
_SCOPE_SELECTORS: Mapping[str, dict[str, Any]] = {
    scope: {"能力": TARGET_SELECTOR_ABILITY, "范围": scope} for scope in TARGET_SCOPES
}

#: 「只有 `范围`（外加可选的 `能力`）」的 selector——`_target_select` 走**快路**的判据。
#:
#: 这种 selector 的生存筛选、排除自身、身份、状态与排序字段都使用缺省值；
#: 自身/当前目标快路按同一套默认资格筛选，
#: 省掉六趟 `selector.get`、五次 `str()`、四次列表重建与 `排序 / 数量` 的取值切片。
#: `_SCOPE_SELECTORS` 里那些对象就是这一形态；「选择目标」的完整写法会先过 `parse_node`，
#: 到 `_target_select` 时已经是另一份 `dict`，不会误判。
#:
#: **给「选择目标」添新的默认字段时，`_target_select` 的快路必须一起改**——所以这张集合与快路
#: 写在同一个文件、紧挨着，改一处就能看见另一处。实测：一场 12,383 次调用里 11,682 次（94.3%）
#: 走快路，单次 6,723.7 → 5,674.8 ns。
_TARGET_SELECTOR_BARE_KEYS = frozenset({"能力", "范围"})

#: 这些范围名本身即「全体」，`_target_select` 默认取全部候选，不必再写「选择全部」。
#: 「全体」虽也是全体，但它 = 敌我全算，语义不同，仍走普通计数；「敌方全体」只取敌方一侧。
_SELECT_ALL_SCOPES = frozenset({"敌方全体"})


class TargetingRuntime:
    """在能力运行时提供的规则目录与资源读取口径上执行选择。"""

    def _select_targets(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        value: object,
    ) -> list[Fighter]:
        """解析一个「目标/来源目标/归属」字段。

        三种写法都接受：

            （省略）                 -> 与原实现一致，即「当前目标」
            "当前目标"               -> 简写，只指定范围
            {能力: 选择目标, 范围: …} -> 完整写法

        省略没有取「自身」，虽然「自身」占全部目标的 84%（16270/18647）：各调用点
        传进来的 `target` 语义不同，把缺省改成「自身」会让 19 张功法改变行为
        （1967 场语料对照实测）。所以省略保持原语义，「自身」必须显式写出。
        """
        if context is None:
            return self._target_select(context, source, target, self._target_selector(value))
        if context.target_override is not None:
            selector, targets = context.target_override
            if value is selector:
                return list(targets)
        cached = context.target_selector_cache.get(id(value))
        if cached is None or cached[0] is not value:
            selector = self._target_selector(value)
            scope = str(selector.get("范围") or DEFAULT_TARGET_SCOPE)
            simple = (
                scope
                if selector.keys() <= _TARGET_SELECTOR_BARE_KEYS
                and scope in {"自身", DEFAULT_TARGET_SCOPE}
                else None
            )
            cached = (value, selector, simple)
            context.target_selector_cache[id(value)] = cached
        _, selector, simple_scope = cached
        if simple_scope is None:
            return self._target_select(context, source, target, selector)
        if self._target_anchor_invalid(context, target, simple_scope):
            return []
        chosen = source if simple_scope == "自身" else target
        return self._single_target(chosen)

    def _target_selector(self, value: object) -> Mapping[str, Any]:
        if value is None:
            selector = _SCOPE_SELECTORS[DEFAULT_TARGET_SCOPE]
        elif isinstance(value, str):
            scope = value.strip()
            if scope not in TARGET_SCOPES:
                raise ValueError(
                    "未知目标范围:"
                    + (scope or "<空>")
                    + ";可用:"
                    + ",".join(TARGET_SCOPES)
                )
            selector = _SCOPE_SELECTORS[scope]
        elif isinstance(value, Mapping):
            selector = value
        else:
            raise TypeError("目标字段必须是范围名或选择目标对象")
        if self.catalog.parse_node(selector).executor != "选择目标":
            raise ValueError("目标字段必须使用选择目标")
        return selector

    @staticmethod
    def _single_target(
        chosen: Fighter | None,
    ) -> list[Fighter]:
        if chosen is None or not chosen.alive:
            return []
        return [chosen]

    @staticmethod
    def _target_anchor_invalid(context: BattleContext | None, target: Fighter | None, scope: str) -> bool:
        anchor = context.current_target_anchor if context is not None else None
        return bool(scope == "当前目标" and anchor and target is not None
            and target.id == anchor[0] and target.side != anchor[1])

    def _target_select(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        selector: Mapping[str, Any],
        *_,
    ) -> list[Fighter]:
        scope = str(selector.get("范围") or DEFAULT_TARGET_SCOPE)
        if self._target_anchor_invalid(context, target, scope):
            return []
        if selector.keys() <= _TARGET_SELECTOR_BARE_KEYS and scope in {"自身", DEFAULT_TARGET_SCOPE}:
            return self._single_target(source if scope == "自身" else target)
        candidates = self._target_candidates(context, source, target, selector, scope)
        candidates = self._filter_target_candidates(candidates, source, selector)
        order_value = selector.get("排序") or "默认"
        orders = (
            [str(order_value)]
            if isinstance(order_value, str)
            else [str(value) for value in order_value]
        )
        if "随机" in orders:
            candidates = list(candidates)
            context.rng.shuffle(candidates)
            orders = [value for value in orders if value != "随机"]
        if orders:
            candidates = sorted(
                candidates,
                key=lambda value: tuple(
                    self._target_sort_value(context, value, order) for order in orders
                ),
            )
        count = (
            len(candidates)
            if selector.get("选择全部", False) or scope in _SELECT_ALL_SCOPES
            else max(1, int(selector.get("数量", 1)))
        )
        return candidates[:count]

    def _target_candidates(
        self,
        context: BattleContext,
        source: Fighter | None,
        target: Fighter | None,
        selector: Mapping[str, Any],
        scope: str,
    ) -> list[Fighter | None]:
        frame = context.event_stack[-1] if context.event_stack else None
        if scope == "自身":
            candidates = [source]
        elif scope == "当前目标":
            candidates = [target]
        elif scope == "效果来源":
            candidates = [source]
        elif scope == "事件来源":
            candidates = [frame.source] if frame else []
        elif scope == "事件承受者":
            candidates = [frame.target] if frame else []
        elif scope == "行动者":
            actor = (
                context.fighter_by_id(str(frame.facts.get("行动者") or ""))
                if frame
                else None
            )
            candidates = [actor] if actor else []
        elif scope in {"己方", "友方全体"}:
            candidates = context.allies_of(source, alive=None)
        elif scope == "本编组":
            candidates = [
                value
                for value in context.allies_of(source, alive=None)
                if source.combat_group_id
                and value.combat_group_id == source.combat_group_id
            ]
        elif scope in {"友方单位", "其他己方"}:
            candidates = [
                value
                for value in context.allies_of(source, alive=None)
                if value is not source and (not source.combat_group_id
                    or value.combat_group_id != source.combat_group_id)
            ]
        elif scope in {"敌方", "敌方全体", "链式"}:
            # 链式不是新执行器：按敌方候选 + 数量/排序选出一列目标，
            # 每个后续目标由伤害/状态的群体衰减处理。
            # 「敌方全体」同「敌方」候选集（所有敌人、不含自己人），区别仅在
            # `_target_select` 里默认取全部（见 _select_all_scope）。
            candidates = context.enemies_of(source, alive=None)
        elif scope in {"全体", "任意"}:
            candidates = list(context.fighters)
        elif scope == "关联对象":
            name = str(selector.get("关联") or "")
            ids = [
                item["另一方"] if item["一方"] == source.id else item["一方"]
                for item in context.relations
                if item["名称"] == name and source.id in {item["一方"], item["另一方"]}
            ]
            candidates = [
                fighter for value in ids if (fighter := context.fighter_by_id(value))
            ]
        elif scope == "主人":
            owner = context.fighter_by_id(source.owner_id)
            candidates = [owner] if owner else []
        elif scope == "控制者":
            owner = context.fighter_by_id(source.controller_id)
            candidates = [owner] if owner else []
        elif scope == "本编组主战者":
            candidates = [
                value
                for value in context.allies_of(source, alive=None)
                if source.combat_group_id
                and value.combat_group_id == source.combat_group_id
                and value.group_role == "主战者"
            ]
            candidates.sort(
                key=lambda value: (
                    value.alive,
                    value.value("攻击"),
                    value.value("血气上限"),
                    value.value("防御"),
                    -context.fighter_order.get(value.id, 0),
                ),
                reverse=True,
            )
        else:
            raise ValueError(f"未知目标范围:{scope }")
        return candidates

    def _filter_target_candidates(
        self,
        candidates: list[Fighter | None],
        source: Fighter | None,
        selector: Mapping[str, Any],
    ) -> list[Fighter]:
        candidates = [value for value in candidates if value is not None]
        life = str(selector.get("生存状态") or "存活")
        if life == "存活":
            candidates = [value for value in candidates if value.alive]
        elif life == "死亡":
            candidates = [value for value in candidates if not value.alive]
        if selector.get("排除自身", False):
            candidates = [value for value in candidates if value is not source]
        combatant_type = str(selector.get("身份") or "")
        if combatant_type:
            candidates = [
                value
                for value in candidates
                if value.combatant_type == combatant_type
                or combatant_type in value.tags
            ]
        status_name = str(selector.get("拥有状态") or "")
        if status_name:
            candidates = [
                value
                for value in candidates
                if any(status.name == status_name for status in value.statuses)
            ]
        if selector.get("排除有护盾", False):
            candidates = [value for value in candidates if value.shield <= 0]
        if selector.get("排除无负面", False):
            candidates = [
                value
                for value in candidates
                if any(status.category == "负面" for status in value.statuses)
            ]
        excluded_full = selector.get("排除满值")
        if excluded_full:
            resources = (
                tuple(str(value) for value in excluded_full)
                if isinstance(excluded_full, (list, tuple))
                else (str(excluded_full),)
            )
            for resource in resources:
                eligible = []
                for candidate in candidates:
                    current, maximum = self._resource_values(candidate, resource)
                    if current < maximum:
                        eligible.append(candidate)
                candidates = eligible
        return candidates

    def _target_sort_value(
        self, context: BattleContext, value: Fighter, order: str
    ) -> float:
        """目标排序键；数字越小越靠前。"""

        if order in {"默认", "参战位序"}:
            return float(context.fighter_order.get(value.id, 0))
        if order == "血气比例从低到高":
            return value.health / max(1.0, value.health_max)
        if order == "血气比例从高到低":
            return -value.health / max(1.0, value.health_max)
        if order in {"神魂比例从低到高", "精神比例从低到高", "护盾比例从低到高"}:
            resource = order[:2]
            current, maximum = self._resource_values(value, resource)
            return current / max(1.0, maximum)
        if order == "有效气血比例从低到高":
            return (value.health + value.shield) / max(1.0, value.health_max)
        if order == "速度从高到低":
            return -value.value("速度", 100)
        if order == "行动条从高到低":
            return -context.action_progress.get(value.id, 0)
        if order == "负面层数从多到少":
            return -sum(
                max(1, int(status.stacks))
                for status in value.statuses
                if status.category == "负面"
            )
        raise ValueError(f"未知目标排序:{order }")
