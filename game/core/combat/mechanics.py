"""由原子能力 JSON 驱动的通用战斗执行器。

双份设定：本注释 + 文档/设计/战斗规则总纲.md 第 12/20 条、联锁链.md。
一次主行动，或一次独立触发，产生一条根链。
响应ID小号先响应，同ID随机；链节先发后置，后加入的先结算。
战场环境是伤害累积驱动的阶段加速器；单次大伤害可跨多个阶段。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence, Mapping
from .models import (
    BattleContext,
    EventFrame,
    Fighter,
    Skill,
    StatusState,
    ModifierMap,
    compile_definition_copy,
    copy_skills,
    copy_value,
    record_values,
    same_definition,
)

import bisect
import copy
import math
from itertools import chain, filterfalse
from operator import attrgetter, itemgetter
from typing import Any

from .contracts import BattleEvent
from .chains import ChainRuntime
from .foundation import EVENT_LISTENER_SORT_ORDER
from .response_chain import ResponseChain, ResponseWindow

#: 只有这两类来源的监听进响应链；兵势、状态、伤势、战丹、器律、战场环境与战场规则都是
#: 链外内部触发，在事件当刻直接执行，不参与结果窗口。
CHAIN_SOURCE_CATEGORIES = frozenset({"功法", "真意"})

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
    "链式": "enemies",
    "全体": "everyone",
    "任意": "anyone",
    "关联对象": "related",
    "主人": "owner",
    "控制者": "controller",
    "本编组主战者": "group_leader",
}

#: 目标字段省略时指向谁。
#:
#: 必须是「当前目标」，因为各调用点传进来的 `target` 语义不同：多数是出效果者自身，
#: 但 `来源目标`/`接收目标`/`归属目标` 以及遍历选出的目标传的是别的参战者。
#: 实测把它改成「自身」会让 19 张功法改变行为（1967 场语料对照：1948 一致 / 19 差异），
#: 所以省略的缺省语义**必须与原实现一致**；「自身」只在显式写出时才生效。
DEFAULT_TARGET_SCOPE = "当前目标"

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


#: 排序键里的「位次」取法：候选合并按位次排（见 `_listeners_for`）。
#: 用 `itemgetter` 而不是 lambda：键就是条目元组的第 0 项，C 层取法省掉一层 Python 帧。
_POSITION = itemgetter(0)

#: 监听条目的**字段布局唯一出处**（`_ListenerSink.add` 按这个次序造，`_dispatch_event` 按同一
#: 次序解包读）。加新字段（比如把解析好的 `RuleNode`、预计算的名额上限带下去）**一律追加在末尾**，
#: 不许插队——第 0 项是**排序键里的位次**，插队会静默改结算先后；读处用解包而不是下标，插队比
#: 追加更容易漏改一处。长度与次序由 `_validate_listener_entries` 在**每次真重建后逐条核**，
#: 核不过就抛错（宁可当场报错，不许静默错位）。
_LISTENER_ENTRY_FIELDS = (
    "位次",
    "持有者",
    "触发编号",
    "名额键",
    "来源能力",
    "构筑实例",
    "节点",
    "元素构成",
    "条件",
    "行动上限",
    "战斗上限",
    "效果",
    "条件确定性",
    "激活键",
    "响应等级",
    "根链上限",
    "结算阶段",
    "同源根链上限",
    "来源类别",
    "功法类型",
    "威力倍率",
)
_LISTENER_ENTRY_LEN = len(_LISTENER_ENTRY_FIELDS)


def _validate_listener_entries(ordered: Mapping[str, tuple]) -> None:
    """每次真重建后逐条核监听条目的长度：布局一处定义、一处校验（规矩 ⑥）。"""

    for event_name, entries in ordered.items():
        for entry in entries:
            if len(entry) != _LISTENER_ENTRY_LEN:
                raise ValueError(
                    f"监听条目布局不合：事件 {event_name } 上有 {len (entry )} 个字段，"
                    f"应为 {_LISTENER_ENTRY_LEN }（{_LISTENER_ENTRY_FIELDS }）"
                )


class _CandidateList(list):
    """`_listeners_for` 交出来的候选表，额外记住「这份是在哪一版监听表上按关系判定筛过的」。

    派发循环拿到它以后，只要监听表版本没变就不用再逐候选问一遍关系（`已筛`）；
    版本一变（换阵营 / 重建索引导致换表）就整体退回逐条判定。缺这个属性的普通 `list`
    按「未筛」处理，
    语义与从前逐条判定完全一致。

    **给新加的派发点的一句话**：拿到候选表**别假设它一定筛过**——它可能是普通 `list`
    （例如调用方替换候选表，或关系判定抛错走了未筛兜底），也可能是上个版本筛的。只须照
    `_dispatch_event` 的写法比一次 `filtered_version != context.listener_table_version`，
    对不上就逐条问；反过来「当它一定筛过、于是干脆不判定」会**静默漏触发**。
    """

    __slots__ = ("filtered_version", "uncapped", "count_stamp")

    def __init__(
        self, values: Iterable[tuple[int, Any]] = (), *, filtered_version: int
    ) -> None:
        super().__init__(values)
        self.filtered_version = filtered_version
        self.uncapped = None
        self.count_stamp = None

    def available(self, context: BattleContext) -> list[tuple[int, Any]]:
        # 短表也可能在名额耗尽后被重复派发数千次；同样缓存耗尽结果，
        # 让空候选直接返回，不再反复进事件栈和逐条检查名额。
        if not self:
            return self
        stamp = self.count_stamp
        budget_version = context.listener_budget_version
        if (
            stamp is None
            or stamp[0] != context.action_number
            or stamp[1] is not context.trigger_counts
            or stamp[2] is not context.battle_trigger_counts
            or stamp[3] != context.chain_serial
            or stamp[5] is not context.support_window
        ):
            self.uncapped = None
        elif (self.uncapped is not None and not self.uncapped) or stamp[
            4
        ] == budget_version:
            # 没有新监听耗尽名额，上一轮筛选结果仍有效。长候选表会在同一根链内经历很多
            # 没有监听成功的事件；不必为这些事件重复扫描整张候选表。
            # 若整表已经耗尽，其他监听继续耗费名额也不会使本表重新可用。
            return self if self.uncapped is None else self.uncapped
            # 同一行动/根链中名额单调消耗，只需复筛上次尚未耗尽的条目。
            # 回滚会替换计数字典，上面的身份检查会恢复整表。
        self.count_stamp = (
            context.action_number,
            context.trigger_counts,
            context.battle_trigger_counts,
            context.chain_serial,
            budget_version,
            context.support_window,
        )
        counts = context.trigger_counts
        battle_counts = context.battle_trigger_counts
        support_counts = context.support_window
        values = self if self.uncapped is None else self.uncapped
        uncapped = [
            pair
            for pair in values
            if (
                not pair[1][12]
                or not (
                    pair[1][9]
                    and counts.get(pair[1][13], 0) >= pair[1][9]
                    or pair[1][10]
                    and battle_counts.get(pair[1][13], 0) >= pair[1][10]
                )
            )
            and not (
                (limit := int((pair[1][6] or {}).get("自身行动间隔最多触发", 0) or 0))
                and support_counts.get(pair[1][13], 0) >= limit
            )
        ]
        if len(uncapped) != len(values):
            self.uncapped = uncapped
        return self if self.uncapped is None else self.uncapped


class _ListenerSink:
    """监听汇总口：把各处声明的监听收成「事件 → 监听列表」，并算好排序键与名额键。

    单独成一个对象是因为各路来源（被动、兵势、状态、战场环境、战场规则）都要往
    同一张表里写，而键的构造规则只该有一份。
    """

    #: 排序键里「参战位序」那一项的下标：**由 `foundation.EVENT_LISTENER_SORT_ORDER`
    #: 算出来**，不写字面量。那张单子是排序键布局的唯一出处（启动期按顺序逐字校验），
    #: 所以加减字段时这里跟着走；`_passive_listener_entries` 的「按位次重拼」用的就是这个
    #: 下标，写死会静默错位。
    PARTICIPANT_ORDER_INDEX: int = EVENT_LISTENER_SORT_ORDER.index("参战位序")

    def __init__(
        self,
        engine: Any,
        order: tuple[str, ...],
        participant_order: Mapping[str, Any],
        participant_order_fallback: Any = None,
    ) -> None:
        self.engine = engine
        self.order = order
        self.participant_order = participant_order
        self.participant_order_fallback = (
            len(participant_order)
            if participant_order_fallback is None
            else participant_order_fallback
        )
        self.grouped: dict[str, list[tuple[Any, ...]]] = {}

    def add(
        self,
        owner: Fighter,
        listener_id: str,
        node: Mapping[str, Any],
        *,
        source_ability: str = "",
        settlement_order: int = 1,
        build_order: int = 0,
        item_id: str = "",
        ability_order: int = 0,
        effect_order: int = 0,
        source_category: str = "功法",
        technique_type: str = "",
        build_instance: str = "",
        element_composition: Mapping[str, float] | None = None,
        power_multiplier: float = 1.0,
    ) -> None:
        """收一条监听；没有 `事件` 的节点不是监听，直接丢。"""

        event_name = str(node.get("事件") or "")
        if not event_name:
            return
        activation_id = (
            f"{build_instance }:{item_id }:{listener_id }:{ability_order }:{effect_order }"
            if item_id
            else f"{build_instance }:{listener_id }"
        )
        # `每次全场主行动最多触发` 的名额属于**声明**，不属于那一张卡：同一个修士带两张
        # 同名词条时，它们是同一条声明，共用同一个名额（游戏王 HOPT 的口径）。
        # 所以名额键里刻意不含 `build_instance`——那才是区分「第几张」的东西，
        # 含上它等于每张卡各给一个名额，卡面写的「每行动只能使用1次」就被翻倍了。
        # 名额**按修士**算，不跨方合并：对面的同名词条是另一份名额。
        activation_budget = (
            f"{item_id }:{listener_id }:{ability_order }:{effect_order }"
            if item_id
            else listener_id
        )
        # 排序键按 `self.order` 的先后直接拼出来（不进一层 `values` 字典）：
        # `order` 里的字段名与下面这个元组**逐位对应**（`能力序号` 那一位摊成
        # `(能力序号, 效果序号)` 一对）。这张布局的出处是 `foundation.EVENT_LISTENER_SORT_ORDER`，
        # 启动期按顺序逐字校验过；改那张单子时这里要跟着改（`PARTICIPANT_ORDER_INDEX` 自动跟着走）。
        key = (
            self.engine._source_layer(source_category),
            -int(node.get("优先级", 0)),
            int(settlement_order),
            self.participant_order.get(owner.id, self.participant_order_fallback),
            int(build_order),
            str(item_id),
            (int(ability_order), int(effect_order)),
            activation_id,
        )
        self.grouped.setdefault(event_name, []).append(
            (
                key,
                owner,
                activation_id,
                activation_budget,
                str(source_ability),
                str(build_instance),
                node,
                dict(element_composition or {"无相": 100}),
                node.get("条件") or (),
                int(node.get("每次全场主行动最多触发", 0) or 0),
                int(node.get("每场战斗最多触发", 0) or 0),
                node.get("效果") or (),
                self.engine._listener_conditions_deterministic(node.get("条件") or ()),
                (owner.id, activation_budget),
                3,
                int(node.get("每条根链最多触发", 1) or 0),
                "",
                int(node.get("同一事件来源每条根链最多触发", 0) or 0),
                str(source_category),
                str(technique_type),
                float(power_multiplier),
            )
        )


class AbilityRuntime(ChainRuntime):
    """只实现组合语义，不决定具体功法内容。"""

    MAX_EVENT_DEPTH = 32
    MAX_ABILITY_DEPTH = 64
    MAX_REPEAT = 100
    MAX_TRIGGERED_SKILLS = 8
    _condition_type_aliases = {
        "资源类型": "资源",
        "行动类型": "行动类型",
        "技能类型": "技能类型",
    }
    _executors_using_event_context = frozenset(
        {
            "顺序执行",
            "条件执行",
            "随机执行",
            "遍历目标",
            "重复执行",
            "尝试执行",
            "事务执行",
            "造成伤害",
            "恢复资源",
            "消耗资源",
            "支付代价",
            "设置资源",
            "转移资源",
            "转移状态",
            "修改构筑计量",
            "转移伤害",
            "修改事件数值",
            "记录战斗事实",
            "保存结果",
            "回放效果",
        }
    )

    #: `时序.来源层级` 在装配期摊成的「来源 → 序位」（由 `BattleEngine.__init__` 填，
    #: 见 `_source_layer`）。类上先留一份空的：这样任何构造路径下 `_source_layer`
    #: 都只会（在查不到时）报 `ValueError`，不会冒出 `AttributeError`。
    _source_layers: Mapping[str, int] = {}
    _element_generating: Mapping[str, str] = {}
    _element_overcoming: Mapping[str, str] = {}
    _event_names: frozenset[str] = frozenset()
    _event_depth_limit: int = MAX_EVENT_DEPTH
    _ability_depth_limit: int = MAX_ABILITY_DEPTH

    def _choose_target_branch(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        event_amount: float,
        event_values: Mapping[str, Any],
        tags: tuple[str, ...],
    ) -> tuple[Mapping[str, Any], Mapping[str, Any], tuple[Fighter, ...]] | None:
        raw = effect.get("目标分支")
        if raw is None:
            return None
        if isinstance(raw, Mapping):
            mode = str(raw.get("方式") or "顺序")
            branches = raw.get("分支") or ()
        else:
            mode = "顺序"
            branches = raw
        if not isinstance(branches, Sequence) or isinstance(branches, (str, bytes)):
            raise ValueError("目标分支.分支必须是列表")
        eligible = []
        for branch in branches:
            if not isinstance(branch, Mapping):
                raise ValueError("目标分支的每一项必须是对象")
            conditions = branch.get("条件") or ()
            if conditions and not self._conditions_allow(
                context, source, target, conditions, event_amount, event_values, tags
            ):
                continue
            selector = branch.get("目标")
            if not isinstance(selector, Mapping):
                raise ValueError("目标分支.目标必须是选择目标对象")
            resolved = dict(selector)
            if resolved.get("选择全部"):
                raise ValueError("AOE 不能使用目标分支")
            if resolved.get("范围") in {"全体", "任意"}:
                raise ValueError("AOE 不能使用目标分支")
            selected = tuple(self._select_targets(context, source, target, resolved))
            if not selected:
                continue
            eligible.append((branch, resolved, selected))
        if not eligible:
            return None
        if mode in {"权重", "随机"}:
            weights = [
                max(0.0, float(branch.get("权重", 1) or 1)) for branch, _, _ in eligible
            ]
            total = sum(weights)
            if total <= 0:
                return eligible[0]
            roll = context.rng.random() * total
            for item, weight in zip(eligible, weights):
                roll -= weight
                if roll <= 0:
                    return item
            return eligible[-1]
        if mode != "顺序":
            raise ValueError(f"未知目标分支方式：{mode }")
        return eligible[0]

    def _execute_mechanism(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float = 1.0,
        *,
        event_amount: float = 0.0,
        event_values: Mapping[str, Any] | None = None,
        tags: tuple[str, ...] = (),
    ) -> bool:
        if not context.chain_active:
            with self.root_chain(context):
                return self._execute_mechanism(context, source, target, effect, multiplier,
                    event_amount=event_amount, event_values=event_values, tags=tags)
        depth_limit = self._ability_depth_limit
        if context.ability_depth >= depth_limit:
            # 到顶不是报错，是**这一层不再往下执行**：一条合法但很深的连锁（返照家族的
            # `资变` ↔ `伤后` 自环会跨 9 张真意叠上去）不该让整场战斗炸掉。留痕，便于事后审。
            frame = context.event_stack[-1] if context.event_stack else None
            if frame is not None:
                frame.facts["能力链跳过"] = True
            else:
                context.event(
                    "响应跳过", source, target, "能力链达到上限，跳过本次效果",
                    values={"原因": "能力链达到上限", "能力链跳过": True}, dispatch=False,
                )
            context.last_result = {
                "成功": False,
                "能力链跳过": True,
                "执行器": "未执行",
            }
            return False
            # 执行器只是效果节点的**纯函数**，而同一个节点会被反复执行（监听触发一次执行一次）。
            # 按对象身份缓存 `RuleNode`（命中核 `values is`，与 `CombatCatalog._node_cache` 同一
            # 手法、同一前提：节点装配期冻结、一场里不换），省掉纯调用开销——实测这一处
            # **13,259 次调用 / 11,001 次命中 / 现场 10.9 ms**。交给处理器的仍是下面 `dict(effect)`
            # 那份副本，缓存不碰它。
            # 这里**不必判 `context is None`**：上面已经读过 `context.ability_depth`，真为 None 早炸了。
        cached = context.ability_handler_cache.get(id(effect))
        if cached is None or cached[0] is not effect:
            node = self.catalog.parse_node(effect)
            handler = self._ability_handlers.get(node.executor)
            if handler is None:
                raise ValueError(f"战斗核心未实现执行器：{node .executor or '<空>'}")
            if (
                getattr(handler, "__func__", None)
                is AbilityRuntime._ability_conditional
            ):
                handler = self._compile_conditional(effect)
            cached = (
                effect,
                node,
                handler,
                node.executor in self._executors_using_event_context,
                node.executor in {"造成伤害", "恢复资源"} and "属性构成" not in effect,
                node.category == "效果"
                and node.executor not in {"回放效果", "保存结果"},
            )
            context.ability_handler_cache[id(effect)] = cached
        _, node, handler, uses_event, needs_composition, keeps_history = cached
        effective = effect
        if needs_composition and context.current_element_composition:
            effective = dict(effect)
            effective["属性构成"] = dict(context.current_element_composition)
        branch = self._choose_target_branch(
            context,
            source,
            target,
            effect,
            event_amount,
            event_values or {},
            tags if type(tags) is tuple else tuple(tags),
        )
        if branch is None and effect.get("目标分支") is not None:
            context.last_result = {
                "成功": False,
                "执行器": node.executor,
                "目标分支": "无可用分支",
            }
            return False
        previous_override = context.target_override
        if branch is not None:
            _, target_selector, selected = branch
            effective = dict(effective)
            effective["目标"] = target_selector
            effective.pop("目标分支", None)
            context.target_override = (target_selector, tuple(selected))
        before_events = context.event_count
        previous_result = context.last_result
        batch_root = context.ability_depth == 0
        batch_key = (
            f"{node.ability}:{context.event_count}:{len(context.pending_results)}"
        )
        if batch_root:
            context.begin_result_batch(batch_key)
        context.ability_depth += 1
        try:
            if uses_event:
                result = handler(
                    context,
                    source,
                    target,
                    effective,
                    multiplier,
                    event_amount=event_amount,
                    event_values=event_values or {},
                    tags=tags if type(tags) is tuple else tuple(tags),
                )
            else:
                result = handler(context, source, target, effective, multiplier)
        finally:
            context.ability_depth -= 1
            context.target_override = previous_override
        success = True if result is None else bool(result)
        # 原子执行器没有产生新详情时清空旧详情；每次都替换对象，让外层组合
        # 执行器能够按身份判断子效果是否产生了结果。原地更新会混入前次伤害。
        details = (
            context.last_result if context.last_result is not previous_result else {}
        )
        target_results = details.pop("结算目标结果", None)
        context.last_result = {
            **details,
            "成功": success,
            "新增事件数": context.event_count - before_events,
            "能力": node.ability,
            "执行器": node.executor,
        }
        if success and self.catalog.opens_result_window(node.ability):
            for settlement in (target_results if target_results is not None else ({
                "目标": target.id, "事件类型": context.atom_event_kinds(),
                "结果": dict(details),
            },)):
                context.record_atom_result({
                    "能力": node.ability, "执行器": node.executor, "来源": source.id,
                    **settlement,
                })
        if batch_root:
            merged = context.end_result_batch()
            if merged is not None:
                context.pending_results.append(merged)
        if keeps_history:
            # 执行器只读节点（改写技能/状态都是「先深拷、再换字段」），而读历史的一方
            # （`_ability_replay_effect`）自己会先深拷一份，所以这里不必再拷一次。
            # 失败效果仍占用历史窗口位置以保持淘汰时序，但只留失败标记；回放只读取成功条目。
            context.effect_history.append(
                {
                    "来源": source.id,
                    "目标": target.id,
                    "节点": effective,
                    "倍率": multiplier,
                    "成功": True,
                }
                if success
                else {"成功": False}
            )
            del context.effect_history[:-100]
        return success

    def _run_effects(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effects: Sequence[Mapping[str, Any]],
        multiplier: float,
        *,
        event_amount: float = 0.0,
        event_values: Mapping[str, Any] | None = None,
        tags: Iterable[str] = (),
    ) -> bool:
        # 传**原节点**而不是 `dict(child)`：`_execute_mechanism` 自己会造一份 `effective`
        # 再改，节点本身不动；而 `parse_node` 按对象身份记忆化，每次现造一个字典就等于
        # 每次都缓存不中。
        children = effects or ()
        execute = self._execute_mechanism
        shared_values = event_values or {}
        shared_tags = tags if type(tags) is tuple else tuple(tags)
        for child in children:
            if not execute(
                context,
                source,
                target,
                child,
                multiplier,
                event_amount=event_amount,
                event_values=shared_values,
                tags=shared_tags,
            ):
                return False
        return True

    def _ability_sequence(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        return self._run_effects(
            context, source, target, effect.get("效果"), multiplier, **kwargs
        )

    def _ability_conditional(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        conditions = effect.get("条件") or ()
        # 空条件恒成立，先看有没有条件再来问：这一层省掉的是**一次调用与三个实参的求值**，
        # 不是循环体里那点活（见 `_conditions_allow` 的说明）。
        allowed = not conditions or self._conditions_allow(
            context,
            source,
            target,
            conditions,
            kwargs.get("event_amount", 0.0),
            kwargs.get("event_values") or {},
            kwargs.get("tags") or (),
        )
        branch = effect.get("成立效果" if allowed else "不成立效果") or ()
        return self._run_effects(context, source, target, branch, multiplier, **kwargs)

    def _compile_conditional(self, effect: Mapping[str, Any]) -> Callable[..., bool]:
        conditions = effect.get("条件") or ()
        plan = self._compile_condition_sequence(conditions)
        yes, no = effect.get("成立效果") or (), effect.get("不成立效果") or ()
        if all(raw is None for raw, _, _ in plan):
            branch = yes if all(handler for _, handler, _ in plan) else no

            def execute_constant(
                context: BattleContext,
                source: Fighter,
                target: Fighter,
                _effect: Mapping[str, Any],
                multiplier: float,
                *,
                event_amount: float = 0.0,
                event_values: Mapping[str, Any] | None = None,
                tags: Iterable[str] = (),
            ) -> bool:
                if not branch:
                    return True
                return self._run_effects(
                    context,
                    source,
                    target,
                    branch,
                    multiplier,
                    event_amount=event_amount,
                    event_values=event_values,
                    tags=tags,
                )

            return execute_constant

        def execute(
            context: BattleContext,
            source: Fighter,
            target: Fighter,
            _effect: Mapping[str, Any],
            multiplier: float,
            *,
            event_amount: float = 0.0,
            event_values: Mapping[str, Any] | None = None,
            tags: Iterable[str] = (),
        ) -> bool:
            allowed = not conditions or self._evaluate_condition_plan(
                context, source, target, plan, event_amount, event_values or {}, tags
            )
            branch = yes if allowed else no
            if not branch:
                return True
            return self._run_effects(
                context,
                source,
                target,
                branch,
                multiplier,
                event_amount=event_amount,
                event_values=event_values,
                tags=tags,
            )

        return execute

    def _ability_random(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        options = list(effect.get("选项") or ())
        count = min(
            len(options) if not effect.get("是否放回") else self.MAX_REPEAT,
            max(0, int(effect.get("抽取数量", 1))),
        )
        if not options or count <= 0:
            return False
        chosen = (
            [context.rng.choice(options) for _ in range(count)]
            if effect.get("是否放回")
            else context.rng.sample(options, count)
        )
        return self._run_effects(context, source, target, chosen, multiplier, **kwargs)

    def _ability_iterate(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        destinations = self._select_targets(context, source, target, effect.get("目标"))
        if not destinations:
            return False
        ok = True
        for destination in destinations:
            ok = (
                self._run_effects(
                    context,
                    source,
                    destination,
                    effect.get("效果"),
                    multiplier,
                    **kwargs,
                )
                and ok
            )
        return ok

    def _ability_repeat(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        count = int(
            self._resolve_value(
                context,
                effect.get("次数", 1),
                source,
                target,
                kwargs.get("event_amount", 0.0),
                kwargs.get("event_values") or {},
            )
        )
        count = max(0, min(self.MAX_REPEAT, count))
        if count == 0:
            return False
        for index in range(count):
            context.saved_results["当前重复序号"] = index + 1
            if not self._run_effects(
                context, source, target, effect.get("效果"), multiplier, **kwargs
            ) and effect.get("失败时停止", True):
                return False
        return True

    def _ability_attempt(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        success = self._run_effects(
            context, source, target, effect.get("尝试效果"), multiplier, **kwargs
        )
        branch = effect.get("成功效果" if success else "失败效果") or ()
        self._run_effects(context, source, target, branch, multiplier, **kwargs)
        return success

    def _ability_transaction(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        snapshot = self._transaction_snapshot(context)
        if self._run_effects(
            context, source, target, effect.get("效果"), multiplier, **kwargs
        ):
            return True
        self._restore_transaction(context, snapshot)
        self._run_effects(
            context, source, target, effect.get("失败效果"), multiplier, **kwargs
        )
        return False

    @staticmethod
    def _transaction_snapshot(context: BattleContext) -> dict[str, Any]:
        """给「尝试执行」存一份回滚点。

        **别整份 `deepcopy`**：一次尝试要把整场状态拷一遍的话，37 个单位的一场仗光深拷贝就吃掉
        六成时间（实测 12.1M 次 `deepcopy`、42s 里 26s）。这里只存**真会变的那部分**：

        - 标量直接存值（本来就不可变）；
        - 字典字段各拷一层（`attributes` / `cooldowns` / `team_synergy` …）；
        - 状态与技能按对象**浅拷**（改的是 `层数`、`剩余行动`、字段这些标量）；
        - 装配期定死的 `rules`、监听节点直接共享（运行期不原地改）。

        回滚时按同一张清单写回去，并把快照里的容器再拷一层，保证这份回滚点用过还能再用。
        """

        return {
            "fighters": {
                fighter.id: AbilityRuntime._snapshot_fighter(fighter)
                for fighter in context.fighters
            },
            "left_ids": [fighter.id for fighter in context.left_team],
            "right_ids": [fighter.id for fighter in context.right_team],
            # 这几样**结构不固定**（记录值是变长列表、判定覆盖里还嵌字典），浅拷会漏掉嵌套那一层，
            # 回滚就不干净了——实测浅拷会让事件数变（14426 → 18055），所以规矩是：**拿不准就深拷**。
            "records": copy.deepcopy(context.records),
            "relations": copy.deepcopy(context.relations),
            "rules": copy.deepcopy(context.battle_rules),
            "progress": dict(context.action_progress),
            "action_delay": dict(context.action_delay),
            "counters": dict(context.ability_counters),
            "saved": copy.deepcopy(context.saved_results),
            "event_count": context.event_count,
            "captured_event_count": len(context.events),
            # 历史窗口会从头淘汰旧条目，不能只保存长度并截尾恢复。
            # 条目发布后只读；回放方另做深拷，因此这里只保存窗口副本。
            "effect_history": list(context.effect_history),
            "rng_state": context.rng.getstate(),
            "trigger_counts": dict(context.trigger_counts),
            "support_window": dict(context.support_window),
            "battle_trigger_counts": dict(context.battle_trigger_counts),
            "battle_rule_serial": context.battle_rule_serial,
            "judgement_overrides": copy.deepcopy(context.judgement_overrides),
            "dead_reported": set(context.dead_reported),
            "action_intent": copy.deepcopy(context.action_intent),
            "last_result": copy.deepcopy(context.last_result),
            "triggered_skill_depth": context.triggered_skill_depth,
            "response_runtime": {
                "root_id": context.current_root_chain_id,
                "roots": {key: (root, dict(root.trigger_counts), dict(root.source_counts), len(root.windows))
                          for key, root in context.root_chains.items()},
                "counts": dict(context.response_chain_counts),
                "source_counts": dict(context.response_chain_source_counts),
                "budget": (context.response_turn, context.response_count),
                "pending": list(context.pending_results),
                "extreme": list(context.pending_extreme_responses),
                "misses": list(context.trigger_misses),
                "batch": (context._atom_batch_depth, context._atom_batch_key,
                          list(context._atom_batch_results), list(context._atom_batch_events)),
            },
            "frames": [
                {
                    "frame": frame,
                    "kind": frame.kind,
                    "source": frame.source,
                    "target": frame.target,
                    # 事实表按**一层浅拷**：事实里的键是就地替换的（`facts["当前数值"] = …`），
                    # 值本身没有原地改的写法；深拷事件栈是这份回滚点里最贵的一块（一次尝试
                    # 少则几层、多则上百层）。这一条用 A/B 逐事件对照与十条语料通道把关。
                    "facts": dict(frame.facts),
                    "tags": set(frame.tags),
                    "cancelled": frame.cancelled,
                    "transformed_kind": frame.transformed_kind,
                    "original_kind": frame.original_kind,
                }
                for frame in context.event_stack
            ],
        }

        #: 回滚点里按「拷一层」处理的字典字段（值多半是标量或改不动的映射）。

    _SNAPSHOT_DICTS = (
        "attributes",
        "cooldowns",
        "cooldown_versions",
        "inventory",
        "consumed_items",
        "forms",
        "form_modifiers",
        "five_elements",
        "battle_profile",
        "team_synergy",
    )
    #: 回滚点里按「列表浅拷」处理的字段。
    _SNAPSHOT_LISTS = ("passives", "tactic")
    _SNAPSHOT_CONTAINERS = frozenset(
        (
            *_SNAPSHOT_DICTS,
            *_SNAPSHOT_LISTS,
            "statuses",
            "skills",
            "base_form_skills",
            "tags",
        )
    )
    _SNAPSHOT_SCALAR_FIELDS = tuple(
        filterfalse(_SNAPSHOT_CONTAINERS.__contains__, Fighter.__slots__)
    )
    _SNAPSHOT_SCALAR_GETTER = attrgetter(*_SNAPSHOT_SCALAR_FIELDS)

    @staticmethod
    def _snapshot_instances(
        values: Iterable[Skill | StatusState],
    ) -> list[tuple[type, dict[str, Any]]]:
        # 快照只需要字段状态，无须先制造几千个临时 Skill/StatusState 对象。
        # 保留类型与独立字段表，真正回滚时才重建对象；字段的浅拷语义不变。
        return [value.snapshot_state() for value in values]

    @staticmethod
    def _restore_instances(values: Iterable[tuple[type, dict[str, Any]]]) -> list[Any]:
        restored = []
        for kind, state in values:
            value = kind.__new__(kind)
            value.__dict__.update(state)
            restored.append(value)
        return restored

    @staticmethod
    def _snapshot_fighter(fighter: Fighter) -> dict[str, Any]:
        if type(fighter) is Fighter:
            # 固定字段批量读取；大多数尝试成功，不必在每份快照上逐字段筛类型。
            # 恢复时仍跳过原来的可变值。规则缓存通常是字典，不额外保留它。
            scalars = dict(
                zip(
                    AbilityRuntime._SNAPSHOT_SCALAR_FIELDS,
                    AbilityRuntime._SNAPSHOT_SCALAR_GETTER(fighter),
                )
            )
            scalars.update(
                {
                    key: value
                    for key, value in fighter.__dict__.items()
                    if key not in AbilityRuntime._SNAPSHOT_CONTAINERS
                    and not isinstance(value, (dict, list, set))
                }
            )
        else:
            # 扩展子类可能自定义属性读取，保留原读取顺序和筛选行为。
            scalars = {
                key: value
                for key, value in chain(
                    ((key, getattr(fighter, key)) for key in Fighter.__slots__),
                    fighter.__dict__.items(),
                )
                if key not in AbilityRuntime._SNAPSHOT_CONTAINERS
                and not isinstance(value, (dict, list, set))
            }
        return {
            "scalars": scalars,
            "dicts": {
                key: dict(getattr(fighter, key))
                for key in AbilityRuntime._SNAPSHOT_DICTS
            },
            "lists": {
                key: list(getattr(fighter, key))
                for key in AbilityRuntime._SNAPSHOT_LISTS
            },
            "tags": set(fighter.tags),
            "statuses": AbilityRuntime._snapshot_instances(fighter.statuses),
            "skills": AbilityRuntime._snapshot_instances(fighter.skills),
            "base_form_skills": (
                None
                if fighter.base_form_skills is None
                else AbilityRuntime._snapshot_instances(fighter.base_form_skills)
            ),
        }

    @staticmethod
    def _restore_fighter(fighter: Fighter, snapshot: Mapping[str, Any]) -> None:
        for key, value in snapshot["scalars"].items():
            if not isinstance(value, (dict, list, set)):
                setattr(fighter, key, value)
        for key, value in snapshot["dicts"].items():
            setattr(fighter, key, dict(value))
        for key, value in snapshot["lists"].items():
            setattr(fighter, key, list(value))
        fighter.tags = set(snapshot["tags"])
        fighter.statuses = AbilityRuntime._restore_instances(snapshot["statuses"])
        fighter.skills = AbilityRuntime._restore_instances(snapshot["skills"])
        fighter.base_form_skills = (
            None
            if snapshot["base_form_skills"] is None
            else AbilityRuntime._restore_instances(snapshot["base_form_skills"])
        )

    @staticmethod
    def _restore_transaction(
        context: BattleContext, snapshot: Mapping[str, Any]
    ) -> None:
        current = {fighter.id: fighter for fighter in context.fighters}
        for fighter_id, values in snapshot["fighters"].items():
            fighter = current.get(fighter_id)
            if fighter is None:
                continue
            AbilityRuntime._restore_fighter(fighter, values)
        context.left_team[:] = [
            current[value] for value in snapshot["left_ids"] if value in current
        ]
        context.right_team[:] = [
            current[value] for value in snapshot["right_ids"] if value in current
        ]
        context.rebuild_indexes()
        context.records = copy.deepcopy(snapshot["records"])
        context.relations = copy.deepcopy(snapshot["relations"])
        context.battle_rules = copy.deepcopy(snapshot["rules"])
        context.mark_listener_index_dirty()
        context.action_progress = dict(snapshot["progress"])
        context.action_delay = dict(snapshot["action_delay"])
        context.ability_counters = dict(snapshot["counters"])
        context.saved_results = copy.deepcopy(snapshot["saved"])
        context.event_count = snapshot["event_count"]
        del context.events[snapshot["captured_event_count"] :]
        context.effect_history[:] = snapshot["effect_history"]
        context.rng.setstate(snapshot["rng_state"])
        context.trigger_counts = dict(snapshot["trigger_counts"])
        context.support_window = dict(snapshot["support_window"])
        context.battle_trigger_counts = dict(snapshot["battle_trigger_counts"])
        context.battle_rule_serial = snapshot["battle_rule_serial"]
        context.judgement_overrides = copy.deepcopy(snapshot["judgement_overrides"])
        context.dead_reported = set(snapshot["dead_reported"])
        context.action_intent = copy.deepcopy(snapshot["action_intent"])
        context.last_result = copy.deepcopy(snapshot["last_result"])
        context.triggered_skill_depth = snapshot["triggered_skill_depth"]
        AbilityRuntime._restore_response_runtime(context, snapshot["response_runtime"])
        for saved in snapshot["frames"]:
            frame = saved["frame"]
            for key in (
                "kind",
                "source",
                "target",
                "cancelled",
                "transformed_kind",
                "original_kind",
            ):
                setattr(frame, key, saved[key])
            frame.facts = dict(saved["facts"])
            frame.tags = set(saved["tags"])

    @staticmethod
    def _restore_response_runtime(context: BattleContext, saved: Mapping[str, Any]) -> None:
        # 根对象与次数字典原地恢复，让仍在栈上的父根上下文继续引用同一份账。
        context.root_chains = {key: values[0] for key, values in saved["roots"].items()}
        for root, counts, sources, window_count in saved["roots"].values():
            root.trigger_counts.clear()
            root.trigger_counts.update(counts)
            root.source_counts.clear()
            root.source_counts.update(sources)
            del root.windows[window_count:]
        context.current_root_chain_id = saved["root_id"]
        root = context.root_chains.get(context.current_root_chain_id)
        if root is not None:
            context.response_chain_counts = root.trigger_counts
            context.response_chain_source_counts = root.source_counts
        else:
            context.response_chain_counts.clear()
            context.response_chain_counts.update(saved["counts"])
            context.response_chain_source_counts.clear()
            context.response_chain_source_counts.update(saved["source_counts"])
        context.response_turn, context.response_count = saved["budget"]
        context.pending_results[:] = saved["pending"]
        context.pending_extreme_responses[:] = saved["extreme"]
        context.trigger_misses[:] = saved["misses"]
        depth, key, results, events = saved["batch"]
        context._atom_batch_depth, context._atom_batch_key = depth, key
        context._atom_batch_results, context._atom_batch_events = list(results), list(events)
        context.listener_budget_version += 1

    @staticmethod
    def _restore_action_checkpoint(
        context: BattleContext, snapshot: Mapping[str, Any]
    ) -> None:
        """恢复行动开始时的战斗状态，但不回退行动序、行动号与随机数。"""

        current = {fighter.id: fighter for fighter in context.fighters}
        for fighter_id, values in snapshot["fighters"].items():
            fighter = current.get(fighter_id)
            if fighter is not None:
                AbilityRuntime._restore_fighter(fighter, values)
        context.left_team[:] = [
            current[value] for value in snapshot["left_ids"] if value in current
        ]
        context.right_team[:] = [
            current[value] for value in snapshot["right_ids"] if value in current
        ]
        context.rebuild_indexes()
        context.records = copy.deepcopy(snapshot["records"])
        context.relations = copy.deepcopy(snapshot["relations"])
        context.battle_rules = copy.deepcopy(snapshot["rules"])
        context.mark_listener_index_dirty()
        context.ability_counters = dict(snapshot["counters"])
        context.saved_results = copy.deepcopy(snapshot["saved"])
        context.event_count = snapshot["event_count"]
        del context.events[snapshot["captured_event_count"] :]
        context.effect_history[:] = snapshot["effect_history"]
        context.trigger_counts = dict(snapshot["trigger_counts"])
        context.support_window = dict(snapshot["support_window"])
        context.battle_trigger_counts = dict(snapshot["battle_trigger_counts"])
        context.battle_rule_serial = snapshot["battle_rule_serial"]
        context.judgement_overrides = copy.deepcopy(snapshot["judgement_overrides"])
        context.dead_reported = set(snapshot["dead_reported"])
        context.triggered_skill_depth = snapshot["triggered_skill_depth"]
        AbilityRuntime._restore_response_runtime(context, snapshot["response_runtime"])
        for saved in snapshot["frames"]:
            frame = saved["frame"]
            for key in (
                "kind",
                "source",
                "target",
                "cancelled",
                "transformed_kind",
                "original_kind",
            ):
                setattr(frame, key, saved[key])
            frame.facts = dict(saved["facts"])
            frame.tags = set(saved["tags"])

    @staticmethod
    def _ability_listener(*_args, **_kwargs) -> bool:
        return True

    def _mark_listeners_dirty_for_status(
        self, context: BattleContext, status: StatusState
    ) -> None:
        """状态上的监听跟着状态生灭：挂了监听才需要重编监听表。"""

        if status.listeners:
            context.mark_listener_index_dirty()

    def _compiled_listeners(self, context: BattleContext) -> dict[str, tuple]:
        """Compile listeners by event for the current structural battle state.

        除了「事件 → 监听列表」那张排好序的表，还建一张**分桶表**：按
        `(观察角色, 阵营关系)` 分，再按「同侧 / 对侧」预先并好。派发时就不用把整张表
        问一遍——「自身」的监听只可能在当事人身上，「己方 / 敌方」的只可能在本方 /
        对方那几位身上；每一桶里**谁和谁同侧**在装配期就定了，所以按侧并一次就够，
        不必每次派发再逐个持有者比一遍阵营。

        分桶表：`事件名 -> [(观察角色, 阵营关系, 取法)]`，取法是一个字典，键是
        「按谁取」——`自身` 那类键是持有者编号，其余键是阵营，`None` 键是「全给」
        （角色认不出来时的兜底，宁可多问、不许漏问）。
        """

        if not context.listener_index_dirty:
            return context.listener_index
        sink = _ListenerSink(
            engine=self,
            order=tuple(self.catalog.timing["事件监听"]["排序"]),
            participant_order=context.listener_fighter_order,
            participant_order_fallback=(2, 0),
        )
        self._collect_fighter_listeners(context, sink)
        self._collect_field_listeners(context, sink)
        self._collect_rule_listeners(context, sink)
        ordered = {
            event_name: tuple(sorted(values, key=lambda item: item[0]))
            for event_name, values in sink.grouped.items()
        }
        membership = tuple(
            (id(fighter), fighter.id, fighter.side) for fighter in context.fighters
        )
        previous_index = context.listener_index
        unchanged = set()
        previous_membership = context.listener_membership
        # 仅新增单位且已有单位的身份/阵营不变时，未变的监听仍可复用。
        # 新增阵营会改变敌方分桶，成员移除、换阵营也必须重新建立路由。
        if previous_membership == membership or (
            previous_membership
            and set(previous_membership) <= set(membership)
            and {row[2] for row in previous_membership}
            == {row[2] for row in membership}
        ):
            for kind, entries in ordered.items():
                previous = previous_index.get(kind, ())
                if len(previous) == len(entries) and all(
                    a is b for a, b in zip(previous, entries)
                ):
                    unchanged.add(kind)
        context.listener_membership = membership
        context.listener_index = ordered
        # 布局一处定义、重建后逐条核（规矩 ⑥）：新加的字段若只加在造的一侧、忘了读的一侧，
        # 这里就会当场抛错，而不是静默按错位的下标读下去。
        _validate_listener_entries(ordered)
        # 兜底再推一格：真正换表也算一次作废（作废点一律走 `mark_listener_index_dirty`，
        # 这里只是防「有人直接置脏」——多推一格只慢不错）。
        context.listener_table_version += 1
        context.listener_buckets = {
            kind: buckets
            for kind, buckets in context.listener_buckets.items()
            if kind in unchanged
        }
        context.listener_roles = {
            kind: roles
            for kind, roles in context.listener_roles.items()
            if kind in unchanged
        }
        previous_cache = context.listener_candidate_cache
        retained = {"table": ordered}
        if previous_cache.get("table") is previous_index:
            for key, hit in previous_cache.items():
                if isinstance(key, tuple) and key[0] in unchanged:
                    # 未使用的候选无需重造；首次命中时再复制并刷新版本。
                    retained[key] = hit
        context.listener_candidate_cache = retained
        context.listener_index_dirty = False
        return context.listener_index

    def _event_listener_buckets(self, context: BattleContext, event_name: str) -> tuple:
        cached = context.listener_buckets.get(event_name)
        if cached is not None:
            return cached
        entries = context.listener_index.get(event_name)
        if not entries:
            context.listener_buckets[event_name] = ()
            return ()
        sides = tuple(dict.fromkeys(fighter.side for fighter in context.fighters))
        grouped: dict[tuple[str, str], dict[Any, list[tuple[int, Any]]]] = {}
        # 「自身」那一组的取法键是持有者编号，编号要到条目上才知道，所以它那份
        # 「全给」先寄在这儿，收完再挂到最后一位（与原先 `{**by_owner, None: …}` 同序）。
        self_full: dict[tuple[str, str], list[tuple[int, Any]]] = {}
        for position, entry in enumerate(entries):
            node = entry[6]
            role = str(node.get("观察角色") or "来源")
            relation = str(node.get("阵营关系") or "自身")
            key = (role, relation)
            slot = grouped.get(key)
            if slot is None:
                if relation == "自身":
                    slot = {}
                    self_full[key] = []
                elif relation in {"任意己方", "其他己方", "任意敌方"}:
                    slot = {None: []}
                    for side in sides:
                        slot[side] = []
                else:  # 任意（或不认识的关系）：全收，交给动态判定
                    slot = {None: []}
                grouped[key] = slot
            pair = (position, entry)
            owner = entry[1]
            if relation == "自身":
                self_full[key].append(pair)
                slot.setdefault(owner.id, []).append(pair)
            elif relation in {"任意己方", "其他己方"}:
                slot[None].append(pair)
                hits = slot.get(owner.side)
                if hits is not None:
                    hits.append(pair)
            elif relation == "任意敌方":
                slot[None].append(pair)
                for side in sides:
                    if side != owner.side:
                        hits = slot.get(side)
                        if hits is not None:
                            hits.append(pair)
            else:
                slot[None].append(pair)
        for key, full in self_full.items():
            grouped[key][None] = full
        result = [(role, relation, slot) for (role, relation), slot in grouped.items()]
        context.listener_roles[event_name] = {
            role: any(
                r == role and relation in {"自身", "其他己方"}
                for r, relation in grouped
            )
            for role, _ in grouped
        }
        context.listener_buckets[event_name] = result
        return result

    def _event_parties(
        self, context: BattleContext, frame: EventFrame
    ) -> dict[str, Any]:
        """事件里的「当事人」：观察角色 → 那个人。

        收窄候选与动态判定问的是同三个角色，所以**一次算好、两处共用**：动态判定
        原先每次自己造一份（百万次量级），而造它还要按行动者编号查一次人。
        """

        actor_id = str(frame.facts.get("行动者") or "")
        actor = (
            frame.source
            if not actor_id or actor_id == frame.source.id
            else context.fighter_by_id(actor_id) or frame.source
        )
        return {"来源": frame.source, "承受者": frame.target, "行动者": actor}

    def _listener_conditions_deterministic(
        self, conditions: Sequence[Mapping[str, Any]]
    ) -> bool:
        """Whether skipping an already-capped listener's conditions preserves RNG state."""

        def visit(value: object) -> bool:
            if isinstance(value, Mapping):
                ability = value.get("能力")
                if ability is not None:
                    definition = self.catalog.abilities.get(str(ability))
                    if definition is None:
                        return False
                    executor = str(definition.get("执行器") or "")
                    if executor in {"概率条件", "随机数值"}:
                        return False
                    if executor in {"选择目标", "选择技能"}:
                        order = value.get("排序")
                        if order == "随机" or isinstance(order, (list, tuple)) and "随机" in order:
                            return False
                return all(visit(item) for item in value.values())
            if isinstance(value, (list, tuple)):
                return all(visit(item) for item in value)
            return True

        return visit(conditions)

    def _listeners_for(
        self,
        context: BattleContext,
        kind: str,
        frame: EventFrame,
        parties: Mapping[str, Fighter] | None = None,
    ) -> list[tuple[int, Any]]:
        """这一条事件**真正需要问**的监听，带位次、顺序与整张排序表逐条一致。

        候选只按「阵营关系」收：自身 → 当事人一个；任意己方 / 其他己方 → 同侧那几位；
        任意敌方 → 对侧那几位；任意 → 全都给。收到的候选靠位次合并，**顺序与整张表
        一模一样**（同序是硬要求：结算先后决定结果）；真正的判定仍走动态那一步，
        所以这里只会「多给」，不会「漏给」。

        **位次要一起给出来**：事件目标会被 `修改事件目标` 一类效果中途改掉，改完得按
        位次补问「还没问过的那些」，所以调用方要知道每条监听在整张表里的位置。

        **候选表按「监听表 + 当事人」复用**（`context.listener_candidate_cache`）：这一问的
        答案只由两样东西决定——分桶表（跟整张排序表一起挂在 `context.listener_index` 上，
        重建时整个换成新对象）与「当事人」三位（来源 / 承受者 / 行动者）。同一张表下同一个
        签名问出来的候选表**逐条相同**（选取只查表、合并只按位次），所以整表复用与重算等价；
        调用方拿到的仍是同一份只读候选表（从不就地改它）。键里连**监听表对象**一起存，
        表一重建（换阵营 / 状态进出 / 回滚）就整表作废；命中时**逐项核
        身份**——`Fighter` 不可哈希，键里放的是 `id()`，核过身份才敢用。

        **关系判定也一并做在缓存里**：这一问的答案除了分桶表与当事人，还要看
        `_listener_relation_matches`（它要读 `owner.side`），所以缓存的是**筛过**的候选表，
        并带上筛它时的监听表版本号（`_CandidateList.filtered_version`）。派发循环见到
        「版本没变」就跳过逐条判定；版本一变（换阵营会重建索引换表 → `listener_table_version`
        自增）就整体退回逐条判定。`_compiled_listeners` 在本方法开头已经跑过，所以这里拿到的
        版本号一定是这一趟的当前版本；没带这个戳的普通 `list` 一律按「未筛」处理。
        """

        if context.listener_index_dirty:
            self._compiled_listeners(context)
        version = context.listener_table_version
        if parties is None:
            parties = self._event_parties(context, frame)
        table = context.listener_index
        cache = context.listener_candidate_cache
        if cache.get("table") is not table:
            cache.clear()
            cache["table"] = table
        roles = context.listener_roles.get(kind)
        source_ref = parties.get("来源") if roles is None or "来源" in roles else None
        target_ref = (
            parties.get("承受者") if roles is None or "承受者" in roles else None
        )
        actor_ref = (
            parties.get("行动者") if roles is None or "行动者" in roles else None
        )
        if roles is not None:
            if source_ref is not None and not roles.get("来源"):
                source_ref = source_ref.side
            if target_ref is not None and not roles.get("承受者"):
                target_ref = target_ref.side
            if actor_ref is not None and not roles.get("行动者"):
                actor_ref = actor_ref.side
        key = (kind, id(source_ref), id(target_ref), id(actor_ref))
        hit = cache.get(key)
        if (
            hit is not None
            and hit[0] is source_ref
            and hit[1] is target_ref
            and hit[2] is actor_ref
        ):
            pairs = hit[3]
            if isinstance(pairs, _CandidateList) and pairs.filtered_version != version:
                refreshed = _CandidateList(pairs, filtered_version=version)
                # 剩余候选只读共享；available 仍核对根链、行动和计数字典身份。
                refreshed.uncapped = pairs.uncapped
                refreshed.count_stamp = pairs.count_stamp
                cache[key] = (source_ref, target_ref, actor_ref, refreshed)
                pairs = refreshed
            return pairs
        buckets = self._event_listener_buckets(context, kind)
        if not buckets:
            return _CandidateList((), filtered_version=version)
        groups, relations_known = self._collect_listener_groups(buckets, parties)
        if not groups:
            filtered = _CandidateList((), filtered_version=version)
            cache[key] = (source_ref, target_ref, actor_ref, filtered)
            return filtered
        if len(groups) == 1:
            pairs = groups[0]
        else:
            # 多桶合并：一趟 `sorted` 代替 `heapq.merge`。两者**必然同序**——位次是同一条事件
            # 排序表里的下标，每个条目恰好落进一个 `(观察角色, 阵营关系)` 分组、每个分组里恰好
            # 落进一个取法桶，所以各 `groups` 之间的位次**互不相同**，按位次排出来的序列是**唯一**的
            # （`heapq.merge` 那条「键相等时按迭代器先后」的稳定规则在这里根本用不上）。
            # 实测同一批真实候选（2,125 批 / 26,618 条，2~6 个桶）：单条 381.4 ns → 88.3 ns · 4.32×。
            pairs = sorted(chain.from_iterable(groups), key=_POSITION)
            # 判定要读 `owner.side`，而 `owner.side` 只有换阵营才会变、换阵营必然重排位次换表，
            # 所以拿当前版本号封一次「已筛」戳是成立的（见 `_CandidateList`）。
            #
            # **判不出来就一条不筛**：`_listener_relation_matches` 对认不出的角色 / 关系是抛错，
            # 而抛错在原先发生在**派发循环轮到它那一条时**（前面几条的效果已经跑过了）。筛在这里
            # 会把抛错提到循环之前，那就不是「等价改慢」而是改了行为——所以这里一旦抛错，整表退回
            # 未筛（普通 `list`），让循环照原样逐条问、照原样在原来的位置抛。
            # 阵营关系已经由桶选择完成；只需在桶内处理身份排除。未知关系仍交还
            # 派发循环，在原来的监听位置报错，不能提前执行或漏执行前面的监听。
        if not relations_known:
            fallback = list(pairs)
            cache[key] = (source_ref, target_ref, actor_ref, fallback)
            return fallback
            # 响应等级由声明决定，同一派发中执行子链后总会恢复原等级。
            # 在缓存建立时按等级收窄，省去每次派发扫描永久不具资格的条目。
        filtered = _CandidateList(pairs, filtered_version=version)
        cache[key] = (source_ref, target_ref, actor_ref, filtered)
        return filtered

    def _collect_listener_groups(
        self, buckets: object, parties: Mapping[str, Fighter] | None
    ) -> tuple[list[list[tuple[int, Any]]], bool]:
        """按阵营关系收候选桶，返回（分组表, 关系是否都认得）。"""

        groups: list[list[tuple[int, Any]]] = []
        relations_known = True

        for role, relation, by_key in buckets:
            who = parties.get(role)
            if who is None:
                # 角色认不出来：全给，交给动态判定（宁可多问，不许漏问）。
                hits = by_key.get(None)
            elif relation == "自身":
                hits = by_key.get(who.id)
            elif relation in {"任意己方", "其他己方", "任意敌方"}:
                # 「敌方」那一桶的键也是**当事人自己的阵营**：装配时已经按「不是这侧的」
                # 并好了，所以这里与「己方」同一写法。
                hits = by_key.get(who.side)
            else:  # 任意（或不认识的关系）：全收
                hits = by_key.get(None)
            if hits:
                if who is None or relation not in {
                    "自身",
                    "任意己方",
                    "其他己方",
                    "任意敌方",
                    "任意",
                }:
                    relations_known = False
                elif relation == "自身":
                    hits = [pair for pair in hits if pair[1][1] is who]
                elif relation == "其他己方":
                    hits = [pair for pair in hits if pair[1][1] is not who]
                groups.append(hits)

        return groups, relations_known

    def _collect_fighter_listeners(
        self, context: BattleContext, sink: _ListenerSink
    ) -> None:
        """修士自带的监听：被动、独立兵势、普通状态；兵势不走状态索引。

        两者留在同一个循环里是有意的：键值完全相同的那两条，最终靠稳定排序保持这个
        先后；拆成两遍遍历修士就会把次序换掉。

        **被动那一段是按持有者缓存的纯静态段**（见 `_passive_listener_entries`）：回放
        仍发生在「这一位修士的被动位置」上——即同一循环里状态之前，所以「被动在前、
        状态在后」的先后、连同键值相同的那些的先后，都与原先逐条现收一致。
        """

        passive_signature = tuple(
            (
                owner.id,
                owner,
                tuple(owner.passives),
                context.listener_fighter_order.get(owner.id, (2, 0)),
            )
            for owner in context.fighters
        )
        cached_passives = context.listener_passive_index
        if (
            cached_passives is None
            or len(cached_passives) != len(passive_signature)
            or any(
                cached_passives[index][0] != owner.id
                or context.fighter_by_id(cached_passives[index][0]) is not owner
                or len(cached_passives[index][2]) != len(passives)
                or any(a is not b for a, b in zip(cached_passives[index][2], passives))
                or cached_passives[index][3] != order
                for index, (owner_id, owner, passives, order) in enumerate(
                    passive_signature
                )
            )
        ):
            cached_passives = tuple(
                (
                    owner.id,
                    self._passive_listener_entries(context, owner),
                    tuple(owner.passives),
                    context.listener_fighter_order.get(owner.id, (2, 0)),
                )
                for owner in context.fighters
            )
            context.listener_passive_index = cached_passives
        for owner_id, passive_entries, _passives, _order in cached_passives:
            owner = context.fighter_by_id(owner_id)
            for event_name, values in passive_entries.items():
                sink.grouped.setdefault(event_name, []).extend(values)
            # 兵势是独立能力来源，不经过状态索引、状态寿命或状态选择器。
            momentum = owner.momentum
            if momentum is not None:
                for index, node in enumerate(momentum.listeners):
                    sink.add(
                        owner,
                        f"{momentum.name}:{index}",
                        node,
                        source_ability=momentum.name,
                        item_id=momentum.source,
                        ability_order=index,
                        source_category="兵势",
                        build_instance="",
                    )
            for status in owner.statuses:
                if not status.listeners:
                    continue
                item_id = str(status.values.get("战丹编号") or status.name)
                for index, node in enumerate(status.listeners):
                    sink.add(
                        owner,
                        f"{status .name }:{index }",
                        node,
                        source_ability=status.source_ability or status.name,
                        item_id=item_id,
                        ability_order=index,
                        source_category=(
                            "战丹"
                            if status.source == "丹药" or status.values.get("战丹编号")
                            else "状态"
                        ),
                        build_instance=str(status.build_instance or ""),
                    )

    def _passive_listener_entries(
        self, context: BattleContext, owner: Fighter
    ) -> Mapping[str, tuple]:
        """修士**被动**那一段编译好的监听条目（纯静态段，按持有者缓存在场上）。

        为什么这一段是纯静态的：每一条只由两样东西决定，而这两样在一场战斗里都不再变——
        ①`owner.passives` 里那份**装配期**写死的被动表（`_assemble_passive_skill` 生成，
        条目字段 `监听键` / `结算顺序` / `装配位序` / `物品编号` / `能力序号` / `效果序号` /
        `来源类别` / `构筑实例` / `属性构成` / `节点` 全在里面）；②`owner` 在
        `context.listener_fighter_order` 里的队伍/队内位次。派生量（排序键、名额键、条目元组）只额外依赖
        `engine._source_layers` 与 `catalog.timing`（第 2 步起的装配期常量）。
        这一段在一场里被现收 30~60 遍，每遍 2,800 条上下（实测 99.8% 的
        `_ListenerSink.add` 调用出自它），而内容一遍都没变。

        失效判据只有**持有者同一**（缓存里连持有者对象一起存）＋**被动表逐项同一**（长度不等
        即不命中；回滚走 `_restore_fighter`，把被动表原样拷回、装着同一批 dict 对象，所以回滚后
        照旧命中）。位次**不算失效**：位次只是排序键的第四项，而条目里其余的键与值全是被动表与
        装配期常量的纯函数，所以位次一变只需按位次重拼一遍键（见下面那段）。`_restore_transaction`（回滚）会调用
        `rebuild_indexes()` 重建位次。监听键使用与全局位次同序的队伍/队内位次；
        一方队伍长度变化不改变另一方的键，队内重排仍会使受影响的键失效。

        回放：调用方按事件把条目**按原顺序**并进同一张 sink 的同一位置，所以稳定排序的
        先后与逐条现收完全一致。本段之外的动态段（状态监听、战场环境、战场
        规则）一律照旧现收——它们各自会在战斗中变化（状态生灭、环境换阶、
        规则增删），不是纯静态。
        """

        cached = context.listener_passive_cache.get(owner.id)
        order = context.listener_fighter_order.get(owner.id, (2, 0))
        passives = owner.passives
        stamp = tuple(passives)
        # 命中要的是**同一批对象**：持有者身份 + 被动表逐项同一（长度不等即不命中）。
        # 值相等不等于同一批：编号复用时会误命中，把条目挂在已经不在场上的旧持有者身上。
        if (
            cached is not None
            and cached[0] is owner
            and len(cached[1]) == len(stamp)
            and all(a is b for a, b in zip(cached[1], stamp))
        ):
            if cached[2] == order:
                return cached[3]
                # **只有位次变了**：位次只是排序键里的一位（下标见
                # `_ListenerSink.PARTICIPANT_ORDER_INDEX`，由 `foundation.EVENT_LISTENER_SORT_ORDER`
                # 算出），条目里其余的键与值全是「被动表 + 装配期常量」的纯函数（同一批被动对象、
                # 同一 `_source_layers`、同一 `catalog.timing`），输入一个字没动，所以按位次重拼一遍
                # 键即可，不必走 `add` 那一路把每条监听从头再造（取值、类型转换、`节点` 浅拷、
                # 名额键拼串都白做）。实测量到的**九成不命中**都是这一类。
            index = _ListenerSink.PARTICIPANT_ORDER_INDEX
            entries = {
                event_name: tuple(
                    (entry[0][:index] + (order,) + entry[0][index + 1 :],) + entry[1:]
                    for entry in values
                )
                for event_name, values in cached[3].items()
            }
            context.listener_passive_cache[owner.id] = (
                owner,
                cached[1],
                order,
                entries,
            )
            return entries
        sink = _ListenerSink(
            engine=self,
            order=tuple(self.catalog.timing["事件监听"]["排序"]),
            participant_order=context.listener_fighter_order,
            participant_order_fallback=(2, 0),
        )
        for passive in passives:
            for mechanism_id, node in self._passive_listener_nodes(passive):
                sink.add(
                    owner,
                    mechanism_id,
                    node,
                    source_ability=str(passive.get("来源能力") or ""),
                    settlement_order=int(passive.get("结算顺序", 1)),
                    build_order=int(passive.get("装配位序", 0)),
                    item_id=str(passive.get("物品编号") or ""),
                    ability_order=int(passive.get("能力序号", 0)),
                    effect_order=int(passive.get("效果序号", 0)),
                    source_category=str(passive.get("来源类别") or "功法"),
                    technique_type=str(passive.get("功法类型") or ""),
                    build_instance=str(passive.get("构筑实例") or ""),
                    element_composition=passive.get("属性构成"),
                    power_multiplier=float(passive.get("威力倍率", 1.0)),
                )
        entries = {
            event_name: tuple(values) for event_name, values in sink.grouped.items()
        }
        context.listener_passive_cache[owner.id] = (owner, stamp, order, entries)
        return entries

    def _collect_field_listeners(
        self, context: BattleContext, sink: _ListenerSink
    ) -> None:
        """战场环境本阶的常驻监听。"""

        if context.field is None:
            return
        field = context.field
        for index, node in enumerate(field.stage.passive_abilities):
            sink.add(
                field.source,
                f"环境:{field .definition .environment_id }:{field .stage_index }:{index }",
                node,
                source_ability=field.stage.name,
                settlement_order=0,
                item_id=f"环境:{field .definition .environment_id }",
                ability_order=index,
                source_category="战场环境",
            )

    def _collect_rule_listeners(
        self, context: BattleContext, sink: _ListenerSink
    ) -> None:
        """战场规则声明的监听，归属写明的来源修士。"""

        for index, rule in enumerate(context.battle_rules):
            if "运行编号" not in rule:
                context.battle_rule_serial += 1
                rule["运行编号"] = context.battle_rule_serial
            identity = rule["运行编号"]
            owner = context.fighter_by_id(str(rule.get("来源") or "")) or context.left
            for listener_index, node in enumerate(rule.get("监听") or ()):
                sink.add(
                    owner,
                    f"战场:{identity }:{listener_index }",
                    node,
                    source_ability=str(rule.get("名称") or "战场规则"),
                    item_id=f"战场:{identity }",
                    ability_order=listener_index,
                    source_category="战场规则",
                    build_instance=str(rule.get("构筑实例") or ""),
                )

    def _source_layer(self, source: str) -> int:
        """来源类别 → 层级序位。

        `时序.来源层级` 是**装配期的静态内容**（启动期校验过：来源非空且不重复、序位是
        非负且不重复的整数），一场战斗里一个字都不会变；而这里一场要被问 10 万次
        （`_ListenerSink.add` 每收一条监听问一次、`_skill_order_key` 每次排技能问一次）。
        所以 `BattleEngine.__init__` 已在装配期把整张表摊成「来源 → 序位」
        （`_source_layers`），这里只查一次字典；取值与原先逐条扫描**逐字相同**：
        同样是拿 `str(source)` 去比、同样只认**第一条**命中的来源（见 `_source_layers`），
        未登记时同样报 `ValueError`。
        """

        layer_order = self._source_layers.get(str(source))
        if layer_order is None:
            raise ValueError(f"战斗时序未登记来源层级：{source }")
        return layer_order

    def _dispatch_event(
        self,
        context: BattleContext,
        *,
        kind: str,
        source: Fighter,
        target: Fighter,
        amount: float = 0.0,
        values: Mapping[str, Any] | None = None,
        tags: Iterable[str] = (),
        record: bool = True,
        capture: bool = True,
        record_index: int | None = None,
        frame_override: EventFrame | None = None,
    ) -> EventFrame:
        if context.chain_active:
            return self._dispatch_event_body(
                context,
                kind=kind,
                source=source,
                target=target,
                amount=amount,
                values=values,
                tags=tags,
                record=record,
                capture=capture,
                record_index=record_index,
                frame_override=frame_override,
            )
        with self.root_chain(context):
            return self._dispatch_event_body(
                context,
                kind=kind,
                source=source,
                target=target,
                amount=amount,
                values=values,
                tags=tags,
                record=record,
                capture=capture,
                record_index=record_index,
                frame_override=frame_override,
            )

    def _dispatch_event_body(
        self,
        context: BattleContext,
        *,
        kind: str,
        source: Fighter,
        target: Fighter,
        amount: float = 0.0,
        values: Mapping[str, Any] | None = None,
        tags: Iterable[str] = (),
        record: bool = True,
        capture: bool = True,
        record_index: int | None = None,
        frame_override: EventFrame | None = None,
    ) -> EventFrame:
        # 已落地的事实排在其响应产生的子事件之前；前置窗口仍在响应后记录。
        if record_index is None and kind.endswith("后"):
            record_index = len(context.events)
        depth_limit = self._event_depth_limit
        # 到顶之后**这次事件照旧发生、照旧进战报，只是不再往下触发监听**——见
        # `文档/架构/战斗核心.md` 的深度预算边界。留痕：事实里记 `链深度跳过`。
        over_depth = context.event_depth >= depth_limit
        if str(kind) not in self._event_names:
            raise ValueError(f"战斗核心未登记事件：{kind }")
        facts = dict(values or {})
        if kind in {"添加状态后", "移除状态后", "状态层数变化后"}:
            facts["战报状态"] = context.report_statuses(target)
        facts.setdefault("事件", kind)
        facts.setdefault("来源", source.id)
        facts.setdefault("承受者", target.id)
        facts.setdefault("行动者", source.id)
        facts.setdefault("原始数值", float(amount))
        facts.setdefault("当前数值", float(amount))
        facts["根链"] = context.current_root_chain_id or context.chain_serial
        if context.current_root_chain_id:
            facts["链根"] = context.current_root_chain_id
        if context.current_chain_window:
            facts["链窗口"] = context.current_chain_window
        if context.current_response_id:
            facts["响应ID"] = context.current_response_id
            facts["响应条目"] = context.current_response_entry
        if context.current_response_order:
            facts["响应顺序"] = context.current_response_order
        if over_depth:
            facts["链深度跳过"] = True
        frame = frame_override or EventFrame(kind, source, target, facts, set(tags))
        if frame_override is not None:
            frame.facts = {**facts, **frame.facts}
        context.record_event_kind(kind)
        if context.listener_index_dirty:
            self._compiled_listeners(context)
        event_listeners = context.listener_index.get(kind)
        # 当前等级高于全部监听时没有任何回调能运行，故可使用原有空事件路径。
        # 显式链尾条目与深度越界仍走原路径；未编译的测试表保守按最高等级处理。
        if not over_depth and (not event_listeners):
            if record:
                context.event_count += 1
                if (
                    capture
                    and (
                        context.event_capture_filter is None
                        or kind not in context.event_capture_filter
                    )
                    and not (
                        kind in context.event_capture_zero_change_kinds
                        and frame.amount == 0
                        and "变化前数值" in frame.facts
                        and frame.facts["变化前数值"] == frame.facts.get("变化后数值")
                    )
                ):
                    context.events.insert(
                        len(context.events) if record_index is None else record_index,
                        BattleEvent(
                            turn=context.action_number,
                            kind=kind,
                            source=source.name,
                            target=target.name,
                            text=kind,
                            amount=round(frame.amount, 3),
                            values=record_values(self.recorded_facts, frame.facts),
                            tags=tuple(sorted(frame.tags)),
                            ability=context.current_ability,
                            source_id=source.id,
                            target_combatant_id=target.id,
                        )
                    )
            return frame
            # 候选完全为空时，这条事件只需保留事实与战报。此时没有任何监听能改写
            # 目标、标签或数值，也没有子事件；先筛候选再压入事件栈，省掉空派发的栈操作。
        parties = self._event_parties(context, frame)
        if over_depth:
            pairs = []
        else:
            # 事件类型若没有任何监听，候选缓存、关系筛选和排序都没有意义；
            # 仍创建并记录事件，只跳过空调度链。监听表本身由静态/动态索引统一提供，
            # 因此不会漏掉运行时新增的状态监听。
            pairs = (
                self._listeners_for(context, kind, frame, parties)
                if event_listeners
                else []
            )
            # 候选表若已按关系筛过、且监听表版本没变，逐条 `_listener_relation_matches` 就白问
            # （唯一会变的输入是 `owner.side`，换阵营必重建索引换表 → 版本自增）。
            # 版本对不上（真的换过表）就退回逐条判定，语义与从前一致。
        filtered_version = getattr(pairs, "filtered_version", None)
        if filtered_version == context.listener_table_version:
            pairs = pairs.available(context)
        if not pairs:
            if record:
                context.event_count += 1
                if (
                    capture
                    and (
                        context.event_capture_filter is None
                        or kind not in context.event_capture_filter
                    )
                    and not (
                        kind in context.event_capture_zero_change_kinds
                        and frame.amount == 0
                        and "变化前数值" in frame.facts
                        and frame.facts["变化前数值"] == frame.facts.get("变化后数值")
                    )
                ):
                    context.events.insert(
                        len(context.events) if record_index is None else record_index,
                        BattleEvent(
                            turn=context.action_number,
                            kind=kind,
                            source=source.name,
                            target=target.name,
                            text=kind,
                            amount=round(frame.amount, 3),
                            values=record_values(self.recorded_facts, frame.facts),
                            tags=tuple(sorted(frame.tags)),
                            ability=context.current_ability,
                            source_id=source.id,
                            target_combatant_id=target.id,
                        )
                    )
            return frame
        context.event_stack.append(frame)
        context.event_depth += 1
        try:
            if (
                context.suppress_pre_chain_kind
                and frame.kind == context.suppress_pre_chain_kind
            ):
                context.suppress_pre_chain_kind = ""
                response_pairs = []
                reaction_pairs = [
                    pair
                    for pair in pairs
                    if len(pair[1]) >= 20 and str(pair[1][19]) == "应对"
                ]
                war_pairs = [
                    pair
                    for pair in pairs
                    if len(pair[1]) >= 19 and str(pair[1][18]) == "战丹"
                ]
                internal_pairs = [
                    pair
                    for pair in pairs
                    if len(pair[1]) >= 19
                    and str(pair[1][18]) not in {"功法", "真意", "战丹"}
                ]
            else:
                reaction_pairs = [
                    pair
                    for pair in pairs
                    if len(pair[1]) >= 20 and str(pair[1][19]) == "应对"
                ]
                response_pairs = [
                    pair
                    for pair in pairs
                    if not (len(pair[1]) >= 20 and str(pair[1][19]) == "应对")
                    and (
                        len(pair[1]) < 19
                        or str(pair[1][18]) in CHAIN_SOURCE_CATEGORIES
                    )
                ]
                war_pairs = [
                    pair
                    for pair in pairs
                    if len(pair[1]) >= 19 and str(pair[1][18]) == "战丹"
                ]
                internal_pairs = [
                    pair
                    for pair in pairs
                    if len(pair[1]) >= 19
                    and str(pair[1][18]) not in {"功法", "真意", "战丹"}
                ]
            war_pairs = list(war_pairs)
            context.rng.shuffle(war_pairs)
            self._run_internal_listeners(context, frame, war_pairs)
            event_entries = self._event_response_entries(context, frame, response_pairs)
            if event_entries:
                root_id = context.current_root_chain_id or self._new_chain_root(context)
                chain = ResponseChain(context.rng, root_id=root_id, window="事件")
                self._register_chain(context, chain)
                ordered_entries = ResponseWindow(context.rng).order(event_entries)
                previous_order = context.current_response_order
                context.current_response_order = ",".join(
                    entry.entry_id for entry in ordered_entries
                )
                for entry in ordered_entries:
                    if not chain.activate(entry, state=frame.facts) and chain.sealed:
                        break
                previous_chain = context.current_chain
                previous_state = context.current_chain_state
                previous_window = context.current_chain_window
                context.current_chain = chain
                context.current_chain_window = "事件"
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
            self._run_internal_listeners(context, frame, internal_pairs)
            self._run_reaction_listeners(context, frame, reaction_pairs)
            if context.pending_results:
                self._drain_result_windows(context)
            if frame.transformed_kind and frame.transformed_kind in {
                item.kind for item in context.event_stack
            }:
                frame.facts["转化跳过"] = frame.transformed_kind
                frame.transformed_kind = None
            if frame.transformed_kind:
                frame.facts["原事件"] = frame.kind
                frame.facts["事件"] = frame.transformed_kind
            if record and not frame.transformed_kind:
                context.event_count += 1
                if (
                    capture
                    and (
                        context.event_capture_filter is None
                        or frame.kind not in context.event_capture_filter
                    )
                    and not (
                        frame.kind in context.event_capture_zero_change_kinds
                        and frame.amount == 0
                        and "变化前数值" in frame.facts
                        and frame.facts["变化前数值"] == frame.facts.get("变化后数值")
                    )
                ):
                    context.events.insert(
                        len(context.events) if record_index is None else record_index,
                        BattleEvent(
                            turn=context.action_number,
                            kind=frame.transformed_kind or frame.kind,
                            source=frame.source.name,
                            target=frame.target.name,
                            text=frame.transformed_kind or frame.kind,
                            amount=round(frame.amount, 3),
                            values=record_values(self.recorded_facts, frame.facts),
                            tags=tuple(sorted(frame.tags)),
                            ability=context.current_ability,
                            source_id=frame.source.id,
                            target_combatant_id=frame.target.id,
                        )
                    )
            if frame.transformed_kind:
                converted = self._dispatch_event(
                    context,
                    kind=frame.transformed_kind,
                    source=frame.source,
                    target=frame.target,
                    amount=frame.amount,
                    values=frame.facts,
                    tags=tuple(frame.tags),
                    record=record,
                )
                converted.original_kind = frame.original_kind
                return converted
            return frame
        finally:
            context.event_depth -= 1
            context.event_stack.pop()

    @staticmethod
    def _passive_listener_nodes(
        passive: Mapping[str, Any],
    ) -> tuple[tuple[str, dict[str, Any]], ...]:
        """只登记监听节点；被动槽位里的非监听效果不参与事件索引。

        非监听节点在此直接返回空候选；内容验收不能把它们计作已登记的被动监听。
        """

        raw = passive.get("节点")
        if not isinstance(raw, Mapping):
            raise TypeError("被动技能缺少监听节点")
        if str(raw.get("能力") or "") != "监听事件":
            return ()
        return ((str(passive.get("监听键") or "内联被动"), dict(raw)),)

    def _listener_relation_matches(
        self, owner: Fighter, node: Mapping[str, Any], parties: Mapping[str, Any]
    ) -> bool:
        """这条监听此刻该不该问：看它观察的角色与持有者的阵营关系。

        `parties` 由调用方一次算好（见 `_event_parties`）——事件目标中途被改时，
        调用方会重算它再重算候选，所以这里拿到的永远是**当下**的当事人。

        调用点有两处：派发循环逐候选问，以及 `_listeners_for` 建候选表时**整批**筛一遍
        （筛过的表带版本号戳，循环就不必再问）。两处判据完全相同——认不出的角色 / 关系一律
        抛 `ValueError`；`_listeners_for` 那一处**抛了就整表退回未筛**，好让抛错仍发生在
        循环轮到那一条的位置上（见那里的注释）。
        """

        role = str(node.get("观察角色") or "来源")
        observed = parties.get(role)
        if observed is None:
            raise ValueError(f"未知事件观察角色：{role }")
        relation = str(node.get("阵营关系") or "自身")
        if relation == "自身":
            return observed is owner
        if relation == "其他己方":
            return observed is not owner and observed.side == owner.side
        if relation == "任意己方":
            return observed.side == owner.side
        if relation == "任意敌方":
            return observed.side != owner.side
        if relation == "任意":
            return True
        raise ValueError(f"未知阵营关系：{relation }")

    def _conditions_allow(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        conditions: Sequence[Mapping[str, Any]],
        event_amount: float,
        event_values: Mapping[str, Any],
        tags: Iterable[str],
    ) -> bool:
        """这一串条件是否**全部成立**；**空条件恒成立**。

        调用方**先看有没有条件再来问**（`_ability_conditional` / `_dispatch_event`
        两处都是这个写法）：空条件时这次调用，连同三个实参的求值
        （`frame.amount` 是 property、`tuple(frame.tags)` 要现造元组、`dict(values or {})`
        要现拷一份）全都是白付的。实测一场 **21.7 万次调用里 80.6% 是空条件**——循环体一次都不进。
        所以「空条件返回真」在这里只是兜底，热路径不该走到它。

        加新的条件调用点时照这个写法抄：**先判空，再问**。
        """

        # 条件序列来自装配期冻结的内容，执行器只是它的**纯函数**（`parse_node` 自己就按节点
        # 身份缓存）。整批算一次、按序列身份缓存（核 `is` + 核长度兜底），省掉每个条件节点一次
        # `parse_node` 调用——实测这一处 **14,569 次 / 7.1 ms**。交给判定器的仍是自己那份拷贝。
        #
        # **`context` 可能是 `None`**：没有战斗现场时也要问一遍条件。没有 context 就没有
        # 地方存缓存，退回逐条现算——语义一字不差。
        plan = None
        if context is not None:
            cached = context.condition_executor_cache.get(id(conditions))
            if (
                cached is None
                or cached[0] is not conditions
                or len(cached[1]) != len(conditions)
            ):
                cached = (conditions, self._compile_condition_sequence(conditions))
                context.condition_executor_cache[id(conditions)] = cached
            plan = cached[1]
        if plan is None:
            plan = self._compile_condition_sequence(conditions)
        return self._evaluate_condition_plan(
            context, source, target, plan, event_amount, event_values, tags
        )

    def _sample_response_conditions(
        self, context: BattleContext, source: Fighter, target: Fighter,
        conditions: Sequence[Mapping[str, Any]], amount: float,
        values: Mapping[str, Any], tags: Iterable[str],
    ) -> tuple[bool, tuple[Mapping[str, Any], ...]]:
        """随机叶子仅在候选收集时取样；组合结构与确定性叶子留待各阶段重查。"""
        if not conditions:
            return True, ()
        if self._listener_conditions_deterministic(conditions):
            return (not conditions or self._conditions_allow(
                context, source, target, conditions, amount, values, tags
            )), tuple(conditions)

        def sample(raw: Mapping[str, Any]) -> tuple[bool, Mapping[str, Any]]:
            if self.catalog.parse_node(raw).executor == "组合条件":
                # 组合条件与原解释器一样，按声明顺序求完全部子条件。
                children = [sample(child) for child in raw.get("条件") or ()]
                frozen = dict(raw)
                frozen["条件"] = tuple(child for _, child in children)
                relation = str(raw.get("关系") or "全部成立")
                outcomes = [allowed for allowed, _ in children]
                if relation == "全部成立":
                    return all(outcomes), frozen
                if relation == "任一成立":
                    return any(outcomes), frozen
                if relation == "全部不成立":
                    return not any(outcomes), frozen
                raise ValueError(f"未知组合条件关系：{relation}")
            allowed = self._conditions_allow(
                context, source, target, (raw,), amount, values, tags
            )
            if self._listener_conditions_deterministic((raw,)):
                return allowed, raw
            # 只保存在本候选的条件副本中，不写回正式节点或全场执行器缓存。
            return allowed, {"能力": "数值条件", "左值": int(allowed), "右值": 1, "比较": "等于"}

        frozen = []
        for raw in conditions:
            allowed, condition = sample(raw)
            frozen.append(condition)
            if not allowed:
                return False, tuple(frozen)
        return True, tuple(frozen)

    def _compile_condition_sequence(
        self, conditions: Sequence[Mapping[str, Any]]
    ) -> tuple:
        return tuple(
            self._compile_condition_plan_item(
                raw, self.catalog.parse_node(raw).executor
            )
            for raw in conditions or ()
        )

    def _evaluate_condition_plan(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        plan: tuple,
        event_amount: float,
        event_values: Mapping[str, Any],
        tags: Iterable[str],
    ) -> bool:
        for raw, handler, executor in plan:
            if raw is None:
                if not handler:
                    return False
                continue
            if handler is None:
                raise ValueError(f"战斗核心未实现条件执行器：{executor or '<空>'}")
                # 条件处理器只读字段；节点来自装配期冻结的 JSON，直接复用映射可省掉
                # 每个条件、每次监听触发的一次字典复制。
            if not handler(
                context, source, target, raw, event_amount, event_values, tags
            ):
                return False
        return True

    def _compile_condition_plan_item(
        self, raw: Mapping[str, Any], executor: str
    ) -> tuple:
        """编译一条条件；只折叠完全由字面量决定的数值条件。"""

        handler = self._condition_handlers.get(executor)
        if (
            executor == "组合条件"
            and getattr(handler, "__func__", None) is AbilityRuntime._condition_combined
        ):
            children = self._compile_condition_sequence(raw.get("条件") or ())
            relation = str(raw.get("关系") or "全部成立")

            def evaluate_combined(
                context: BattleContext,
                source: Fighter,
                target: Fighter,
                condition: Mapping[str, Any],
                amount: float,
                values: Mapping[str, Any],
                tags: Iterable[str],
            ) -> bool:
                results = [
                    self._evaluate_condition_plan(
                        context, source, target, (child,), amount, values, tags
                    )
                    for child in children
                ]
                relation_value = str(condition.get("关系") or relation)
                if relation_value == "全部成立":
                    return all(results)
                if relation_value == "任一成立":
                    return any(results)
                if relation_value == "全部不成立":
                    return not any(results)
                raise ValueError(f"未知组合条件关系：{relation_value }")

            return (raw, evaluate_combined, executor)
        if (
            executor == "数值条件"
            and getattr(handler, "__func__", None) is AbilityRuntime._condition_numeric
        ):
            left = raw.get("左值")
            right = raw.get("右值")
            if type(left) in (int, float) and type(right) in (int, float):
                return (
                    None,
                    self._compare(
                        float(left), float(right), str(raw.get("比较") or "等于")
                    ),
                    executor,
                )
            left_plan = self._compile_condition_value(left)
            right_plan = self._compile_condition_value(right)
            if left_plan is not None or right_plan is not None:
                relation = str(raw.get("比较") or "等于")
                # 字面量无需在每次判定时经过通用数值分派。动态一侧仍实时求值。
                if left_plan is not None and left_plan[0] == "常量":
                    constant = left_plan[1]

                    def evaluate_left(
                        context: BattleContext,
                        source: Fighter,
                        target: Fighter,
                        condition: Mapping[str, Any],
                        amount: float,
                        values: Mapping[str, Any],
                        _tags: Iterable[str],
                    ) -> bool:
                        right_value = self._resolve_condition_value(
                            context, right_plan, right, source, target, amount, values
                        )
                        return self._compare(constant, right_value, relation)

                    return (raw, evaluate_left, executor)
                if right_plan is not None and right_plan[0] == "常量":
                    constant = right_plan[1]

                    def evaluate_right(
                        context: BattleContext,
                        source: Fighter,
                        target: Fighter,
                        condition: Mapping[str, Any],
                        amount: float,
                        values: Mapping[str, Any],
                        _tags: Iterable[str],
                    ) -> bool:
                        left_value = self._resolve_condition_value(
                            context, left_plan, left, source, target, amount, values
                        )
                        return self._compare(left_value, constant, relation)

                    return (raw, evaluate_right, executor)

                def evaluate(
                    context: BattleContext,
                    source: Fighter,
                    target: Fighter,
                    condition: Mapping[str, Any],
                    amount: float,
                    values: Mapping[str, Any],
                    _tags: Iterable[str],
                ) -> bool:
                    left_value = self._resolve_condition_value(
                        context,
                        left_plan,
                        condition.get("左值"),
                        source,
                        target,
                        amount,
                        values,
                    )
                    right_value = self._resolve_condition_value(
                        context,
                        right_plan,
                        condition.get("右值"),
                        source,
                        target,
                        amount,
                        values,
                    )
                    return self._compare(
                        left_value, right_value, str(condition.get("比较") or "等于")
                    )

                return (raw, evaluate, executor)
        return (raw, handler, executor)

    def _compile_condition_value(self, value: Any) -> tuple | None:
        if type(value) in (int, float):
            return ("常量", float(value))
        if not isinstance(value, Mapping) or "能力" not in value:
            return None
        node = self.catalog.parse_node(value)
        if (
            node.executor == "读取数值"
            and getattr(self._value_handlers.get(node.executor), "__func__", None)
            is AbilityRuntime._value_read
        ):
            return ("读取数值", (node.values, self._compile_read_value(node.values)))
        return None

    def _resolve_condition_value(
        self,
        context: BattleContext | None,
        plan: tuple | None,
        raw: Any,
        source: Fighter | None,
        target: Fighter,
        amount: float,
        values: Mapping[str, Any],
    ) -> float:
        if plan is None:
            return self._resolve_value(context, raw, source, target, amount, values)
        kind, value = plan
        if kind == "常量":
            return value
        node, reader = value
        result = reader(context, source, target, node, amount, values)
        if type(result) is float:
            return result
        if isinstance(result, bool) or not isinstance(result, (int, float)):
            raise TypeError(f"战斗数值必须是数字：{result !r }")
        return float(result)

    def _compile_read_value(self, node: Mapping[str, Any]) -> Callable[..., Any]:
        """预绑定只读数值节点的字段；每次仍重新选目标、读取状态并求值。"""
        origin = str(node.get("来源") or "固定值")
        if origin not in {
            "固定值",
            "自身属性",
            "效果来源属性",
            "目标属性",
            "事件事实",
            "本次数值",
            "构筑计量",
            "状态层数",
            "行动条",
        }:
            return self._value_read
        selector = node.get("目标")
        dependent = (
            origin in {"目标属性", "构筑计量", "状态层数", "行动条"}
            or selector is not None
        )
        if origin == "固定值":
            constant = node.get("固定值", 0)
            read = lambda context, source, selected, amount, values: constant
        elif origin in {"自身属性", "效果来源属性"}:
            attribute = str(node.get("属性") or "")
            read = lambda context, source, selected, amount, values: source.value(
                attribute
            )
        elif origin == "目标属性":
            attribute = str(node.get("属性") or "")
            read = lambda context, source, selected, amount, values: selected.value(
                attribute
            )
        elif origin == "事件事实":
            fact = str(node.get("事实") or "")
            read = lambda context, source, selected, amount, values: values.get(fact, 0)
        elif origin == "本次数值":
            read = lambda context, source, selected, amount, values: amount
        elif origin == "构筑计量":
            counter = str(node.get("计量") or "")
            instance = node.get("构筑实例")
            read = lambda context, source, selected, amount, values: context.ability_counters.get(
                (
                    selected.id,
                    str(instance or context.current_build_instance or "").strip(),
                    counter,
                ),
                0,
            )
        elif origin == "状态层数":
            name = str(node.get("状态") or "")
            read = lambda context, source, selected, amount, values: sum(
                status.stacks for status in selected.statuses.named(name)
            )
        else:
            read = (
                lambda context, source, selected, amount, values: context.action_progress.get(
                    selected.id, 0
                )
                * 100
            )
        percent = node.get("百分比", 100)
        has_low, has_high = "最低值" in node, "最高值" in node
        numeric_bounds = (
            type(percent) in (int, float)
            and (not has_low or type(node["最低值"]) in (int, float))
            and (not has_high or type(node["最高值"]) in (int, float))
        )
        if numeric_bounds:
            percent = float(percent)
            lower = float(node["最低值"]) if has_low else None
            upper = float(node["最高值"]) if has_high else None

        def evaluate(
            context: BattleContext,
            source: Fighter,
            target: Fighter,
            _node: Mapping[str, Any],
            amount: float,
            values: Mapping[str, Any],
        ) -> Any:
            selected = target
            if dependent:
                destinations = self._select_targets(context, source, target, selector)
                if destinations:
                    selected = destinations[0]
            elif context is None or target is None:
                self._select_targets(context, source, target, None)
            value = read(context, source, selected, amount, values)
            if numeric_bounds and type(value) in (int, float):
                value = float(value) * percent / 100.0
                # 与 max(bound, value) / min(bound, value) 同序，包含 NaN 的边界语义。
                if has_low:
                    value = value if value > lower else lower
                if has_high:
                    value = value if value < upper else upper
                return value
            if (
                type(value) in (int, float)
                or isinstance(value, (int, float))
                and not isinstance(value, bool)
            ):
                value = float(value) * float(percent) / 100.0
                if has_low:
                    value = max(float(node["最低值"]), value)
                if has_high:
                    value = min(float(node["最高值"]), value)
            return value

        return evaluate

    def _condition_probability(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        condition: Mapping[str, Any],
        event_amount: float,
        event_values: Mapping[str, Any],
        _tags: Iterable[str],
    ) -> bool:
        chance = (
            self._resolve_value(
                context, condition.get("概率", 0), source, target, event_amount, event_values
            )
            / 100.0
        )
        return self._judgement(context, "概率", chance, who=source)

    def _condition_numeric(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        condition: Mapping[str, Any],
        event_amount: float,
        event_values: Mapping[str, Any],
        _tags: Iterable[str],
    ) -> bool:
        raw_left = condition.get("左值")
        raw_right = condition.get("右值")
        # 语料中大量条件两侧是冻结的数字常量；这些值不需要经过能力节点解析。
        # 动态读取、事件事实和组合数值仍完整走原解析链。
        left = (
            float(raw_left)
            if type(raw_left) in (int, float)
            else self._resolve_value(
                context, raw_left, source, target, event_amount, event_values
            )
        )
        right = (
            float(raw_right)
            if type(raw_right) in (int, float)
            else self._resolve_value(
                context, raw_right, source, target, event_amount, event_values
            )
        )
        return self._compare(left, right, str(condition.get("比较") or "等于"))

    def _condition_status(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        condition: Mapping[str, Any],
        *_,
    ) -> bool:
        destinations = self._select_targets(
            context, source, target, condition.get("目标")
        )
        name = str(condition.get("状态") or "")
        count = sum(
            status.stacks
            for fighter in destinations
            for status in fighter.statuses
            if not name or status.name == name
        )
        relation = str(condition.get("比较") or "存在")
        if relation == "存在":
            return count > 0
        if relation == "不存在":
            return count == 0
        return self._compare(
            count, float(condition.get("层数", 1)), relation.removeprefix("层数")
        )

    def _condition_type(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        condition: Mapping[str, Any],
        _amount: float,
        event_values: Mapping[str, Any],
        _tags: Iterable[str],
    ) -> bool:
        subject = source if str(condition.get("对象") or "目标") == "来源" else target
        kind = str(condition.get("类型") or "")
        expected = str(condition.get("值") or "")
        if kind == "参战身份":
            return subject.combatant_type == expected or expected in subject.tags
        if kind == "形态":
            return subject.form == expected
        if kind == "性别":
            return subject.gender == expected
        aliases = self._condition_type_aliases
        return str(event_values.get(aliases.get(kind, kind), "")) == expected

    def _condition_battle_fact(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        condition: Mapping[str, Any],
        amount: float,
        values: Mapping[str, Any],
        _tags: Iterable[str],
    ) -> bool:
        if context is None or source is None:
            return False
        owners = (
            self._select_targets(
                context, source, target, condition.get("归属")
            )
            if condition.get("归属") is not None
            else [source]
        )
        fact = str(condition.get("事实") or "")
        if not owners or not fact:
            return False
        stored: list[Any] = []
        for owner in owners:
            stored.extend(context.records.get((owner.id, fact), ()))
        mode = str(condition.get("聚合") or "最近")
        if mode == "数量":
            actual = float(len(stored))
        elif mode == "总和":
            actual = sum(float(item) for item in stored if isinstance(item, (int, float)))
        else:
            actual = float(stored[-1]) if stored and isinstance(stored[-1], (int, float)) else 0.0
        relation = str(condition.get("比较") or "等于")
        expected = float(condition.get("数值") or 0)
        return self._compare(actual, expected, relation)

    def _condition_event_fact(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        condition: Mapping[str, Any],
        _amount: float,
        event_values: Mapping[str, Any],
        _tags: Iterable[str],
    ) -> bool:
        actual = event_values.get(str(condition.get("事实") or ""))
        expected = condition.get("值")
        if isinstance(actual, (int, float)) and isinstance(expected, (int, float)):
            return self._compare(float(actual), float(expected), str(condition.get("比较") or "等于"))
        same = str(actual) == str(expected)
        return same if str(condition.get("比较") or "等于") == "等于" else not same

    def _condition_combined(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        condition: Mapping[str, Any],
        amount: float,
        values: Mapping[str, Any],
        tags: Iterable[str],
    ) -> bool:
        results = [
            self._conditions_allow(
                context, source, target, (item,), amount, values, tags
            )
            for item in condition.get("条件") or ()
        ]
        relation = str(condition.get("关系") or "全部成立")
        if relation == "全部成立":
            return all(results)
        if relation == "任一成立":
            return any(results)
        if relation == "全部不成立":
            return not any(results)
        raise ValueError(f"未知组合条件关系：{relation }")

    def _condition_tags(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        condition: Mapping[str, Any],
        _amount: float,
        event_values: Mapping[str, Any],
        event_tags: Iterable[str],
    ) -> bool:
        actual = set(event_tags)
        expected = {str(value) for value in condition.get("事件标签") or ()}
        relation = str(condition.get("关系") or "包含任一")
        if relation == "包含任一":
            return bool(actual & expected)
        if relation == "包含全部":
            return expected <= actual
        if relation == "全部不含":
            return not bool(actual & expected)
        if relation == "为空":
            return not actual
        if relation == "数量至少":
            return len(actual) >= max(1, int(condition.get("数量", 1)))
        raise ValueError(f"未知标签关系：{relation }")

    @staticmethod
    def _compare(left: float, right: float, relation: str) -> bool:
        if relation == "等于":
            return left == right
        if relation == "不等于":
            return left != right
        if relation == "大于":
            return left > right
        if relation == "大于等于":
            return left >= right
        if relation == "小于":
            return left < right
        if relation == "小于等于":
            return left <= right
        return False

    def _ability_derived_percentage(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        key = str(effect.get("属性") or "")
        if not key:
            return False
        amount = float(effect.get("百分比") or 0) * multiplier
        destinations = self._select_targets(context, source, target, effect.get("目标"))
        for destination in destinations:
            destination.derived_percentages[key] = (
                destination.derived_percentages.get(key, 0.0) + amount
            )
            self._sync_derived_attack(destination)
        return bool(destinations)

    def _ability_double_damage(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        """双资源伤害：同一份数值同时削血气与神魂。

        群体衰减与溢出跟「造成伤害」同口径：第 1 个目标吃满，之后每个乘一次衰减；
        溢出按资源各自结算，只按选择顺序给下一个目标承接一次。
        """

        destinations = self._select_targets(context, source, target, effect.get("目标"))
        if not destinations:
            return False
        destinations, falloff = self._group_damage_targets(effect, destinations)
        amount = self._resolve_value(
            context,
            effect.get("数值"),
            source,
            target,
            kwargs.get("event_amount", 0),
            kwargs.get("event_values") or {},
        ) * multiplier
        if amount <= 0:
            return False
        overflow_ratio = min(0.5, max(0.0, float(effect.get("溢出比例", 0) or 0) / 100.0))
        for index, destination in enumerate(destinations):
            share = amount * (falloff ** index)
            following = destinations[index + 1] if index + 1 < len(destinations) else None
            for resource in ("血气", "神魂"):
                resolution = self._apply_damage(
                    context, source, destination, share, resource=resource,
                    damage_form="双资源", defense_rule="真实", bypass_shield=True,
                    can_critical=False, can_block=False, can_lifesteal=False,
                    tags=("双资源", "派生伤害"),
                )
                if overflow_ratio <= 0 or following is None or resolution.overkill <= 0:
                    continue
                self._apply_damage(
                    context, source, following, resolution.overkill * overflow_ratio,
                    resource=resource, damage_form="溢出", defense_rule="真实",
                    bypass_shield=True, can_critical=False, can_block=False,
                    can_lifesteal=False, tags=("溢出", "派生伤害"),
                )
        return True

    @staticmethod
    def _group_damage_targets(
        effect: Mapping[str, Any], destinations: list[Fighter]
    ) -> tuple[list[Fighter], float]:
        """群体伤害边界：最多目标截断，之后每个目标乘一次群体衰减。

        第 1 个目标吃满；第 i 个目标乘 falloff^(i-1)。
        这是伤害效果字段，不放进选择目标：选择负责选谁，伤害负责每个目标吃多少。
        """

        limit = max(0, int(effect.get("最多目标", 0) or 0))
        if limit:
            destinations = destinations[:limit]
        raw_falloff = effect.get("群体衰减", 1.0)
        falloff = min(1.0, max(0.0, 1.0 if raw_falloff is None else float(raw_falloff)))
        return destinations, falloff

    def _ability_damage(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        destinations = self._select_targets(context, source, target, effect.get("目标"))
        if not destinations:
            return False
        destinations, falloff = self._group_damage_targets(effect, destinations)
        overflow_ratio = min(0.5, max(0.0, float(effect.get("溢出比例", 0) or 0) / 100.0))
        success = False
        settlements = []
        coefficient_mode = "攻击系数" in effect or "神识系数" in effect
        for index, destination in enumerate(destinations):
            target_multiplier = multiplier * (falloff ** index)
            element_multiplier, relation = self._element_multiplier(
                context, source, destination, effect
            )
            components: list[tuple[float, str]] = []
            if coefficient_mode:
                attack = float(source.value("攻击", 0.0)) * float(
                    effect.get("攻击系数", 0) or 0
                )
                soul = float(source.value("神识", 0.0)) * float(
                    effect.get("神识系数", 0) or 0
                )
                if attack > 0:
                    components.append((attack, "血气"))
                if soul > 0:
                    components.append((soul, "神魂"))
            else:
                components.append(
                    (
                        self._resolve_value(
                            context,
                            effect.get("数值"),
                            source,
                            destination,
                            kwargs.get("event_amount", 0),
                            kwargs.get("event_values") or {},
                        ),
                        str(effect.get("资源") or "血气"),
                    )
                )
            for component, resource in components:
                amount = component * target_multiplier * element_multiplier
                if (
                    source.current_skill
                    and str(effect.get("伤害形式") or "直接") == "直接"
                ):
                    amount *= max(0.0, self._percent(source, "技能威力"))
                resolution = self._apply_damage(
                    context,
                    source,
                    destination,
                    amount,
                    label=context.current_ability or str(effect.get("名称") or "伤害"),
                    damage_form=str(effect.get("伤害形式") or "直接"),
                    defense_rule=str(effect.get("防御规则") or "普通"),
                    resource=resource,
                    can_miss=bool(effect.get("能否闪避", False)),
                    can_critical=bool(effect.get("能否暴击", True)),
                    can_block=bool(effect.get("能否格挡", True)),
                    lifesteal_ratio=float(effect.get("吸血比例", 0) or 0) / 100.0,
                    tags=tuple(str(value) for value in effect.get("事件标签") or ()),
                    element_facts=(
                        {"五行关系": relation, "五行倍率": element_multiplier}
                        if relation
                        else None
                    ),
                )
                success = resolution.actual_damage > 0 or success
                if (
                    overflow_ratio > 0
                    and index + 1 < len(destinations)
                    and resolution.defeated
                    and resolution.overkill > 0
                ):
                    carry = resolution.overkill * overflow_ratio
                    if carry > 0:
                        self._apply_damage(
                            context,
                            source,
                            destinations[index + 1],
                            carry,
                            label=context.current_ability or "溢出",
                            damage_form="溢出",
                            defense_rule="真实",
                            resource=resource,
                            can_miss=False,
                            can_critical=False,
                            can_block=False,
                            tags=(*tuple(str(value) for value in effect.get("事件标签") or ()), "溢出"),
                        )
                if resolution.actual_damage > 0:
                    self._mark_team_synergy(context, source, effect)
                if resolution.actual_damage > 0:
                    settlements.append({"目标": resolution.target_combatant_id or destination.id,
                        "事件类型": ("造成伤害后",), "结果": resolution.values()})
                context.last_result = {**resolution.values(), "结算目标结果": settlements}
        return success

    def _ability_recover_resource(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        """恢复资源。**资源语义全部来自 `资源.json` 的表**，执行器不认资源名。

        曾经这里有五处 `if 资源 == "血气"` / `"护盾"`：加成属性、事件名、承受方加成
        各查一遍，其中「事件名」那张映射表建完又立刻反解回来
        （`if frame.kind == "获得护盾前": resource = "护盾"`）。加第四个资源必须改代码，
        这正是这个项目其他部分都在避免的事。

        现在每个资源在 `资源.json` 里声明 `恢复前事件` / `恢复后事件` / `加成属性` /
        `受疗加成属性`；两个治愈量属性 `治疗效果`（气血）与 `护盾强度`（护盾）默认
        100，即不缩放卡面数值。精神不设属性，恢复量由卡面数值自己决定。
        """

        requested_resource = str(effect.get("资源") or "血气")
        definition, _resource_field, _cap_attribute, _minimum = (
            self._resource_runtime_entry(requested_resource)
        )
        changed = False
        attempted = False
        total_limit = max(0.0, float(effect.get("总量上限", 0) or 0))
        total_applied = 0.0
        settlements = []
        destinations, falloff = self._group_damage_targets(
            effect, self._select_targets(context, source, target, effect.get("目标"))
        )
        for index, destination in enumerate(destinations):
            target_multiplier = multiplier * (falloff ** index)
            amount = max(
                0.0,
                self._resolve_value(
                    context,
                    effect.get("数值"),
                    source,
                    destination,
                    kwargs.get("event_amount", 0),
                    kwargs.get("event_values") or {},
                )
                * target_multiplier,
            )
            element_multiplier, relation = self._element_multiplier(
                context, source, destination, effect
            )
            amount *= element_multiplier
            baseline_attribute = str(definition.get("加成属性") or "")
            if baseline_attribute:
                # 基准属性（`治疗效果` / `护盾强度`）：加成口径，基准 100 即 ×1.0。
                amount *= max(0.0, self._percent(source, baseline_attribute))
            builtin_bonus = str(definition.get("卡牌加成属性") or "")
            if builtin_bonus:
                # 卡牌自带加成（`治疗加成` / `护盾加成`）：同样是加成口径、基准 100。
                # 两层各管一件事：基准属性调「这张卡的治愈量整体偏强/偏弱」，自带加成是
                # 卡面词条给的——但两者**读法完全相同**，都走 `_percent`。
                amount *= max(0.0, self._percent(source, builtin_bonus))
            before, maximum = self._resource_values(destination, requested_resource)
            if self._healing_blocked(destination, requested_resource):
                continue
            kind = str(definition.get("恢复前事件") or "资源恢复前")
            frame = self._dispatch_event(
                context,
                kind=kind,
                source=source,
                target=destination,
                amount=amount,
                values={
                    "资源": requested_resource,
                    "变化前数值": before,
                    "上限": maximum,
                },
                tags=(*effect.get("事件标签", ()), "恢复", requested_resource),
            )
            if frame.cancelled:
                continue
                # 事件可以被监听者改写，资源身份**不跟着事件名走**：`资源变化` 类监听可能
                # 把事件转成别的名字，但这次恢复的仍然是 `requested_resource`。
            destination = frame.target
            if self._healing_blocked(destination, requested_resource):
                continue
            # 恢复已满不是执行失败；后续顺序效果仍必须继续执行。
            attempted = True
            before, maximum = self._resource_values(destination, requested_resource)
            received = max(0.0, frame.amount)
            healed_bonus_attribute = str(definition.get("受疗加成属性") or "")
            if healed_bonus_attribute:
                received *= max(0.0, self._percent(destination, healed_bonus_attribute))
            applied = min(max(0.0, maximum - before), received)
            if total_limit:
                applied = min(applied, max(0.0, total_limit - total_applied))
                total_applied += applied
            if applied > 0:
                self._set_resource(destination, requested_resource, before + applied)
            after_event = str(definition.get("恢复后事件") or "资源恢复后")
            values = {
                "资源": requested_resource,
                "变化前数值": before,
                "变化后数值": before + applied,
                "实际数值": applied,
                "溢出数值": max(0.0, received - applied),
            }
            if relation:
                values["五行关系"] = relation
                values["五行倍率"] = element_multiplier
            settlements.append({"目标": destination.id, "事件类型": (after_event,),
                                "结果": dict(values)})
            event_tags = (*frame.tags, "恢复", requested_resource)
            self._dispatch_event(
                context,
                kind=after_event,
                source=source,
                target=destination,
                amount=applied,
                values=values,
                tags=event_tags,
            )
            self._dispatch_event(
                context,
                kind="资源变化后",
                source=source,
                target=destination,
                amount=applied,
                values=values,
                tags=(*frame.tags, "增加", requested_resource),
            )
            changed = changed or applied > 0
            if applied > 0:
                self._mark_team_synergy(context, source, effect)
        context.last_result = {"结算目标结果": settlements}
        return changed or attempted

    def _resource_definition(self, resource: str) -> Mapping[str, Any]:
        """`资源.json` 里这个资源的定义。未登记的资源直接报错，不静默走默认分支。"""

        definition = self._resource_definitions.get(resource)
        if definition is None:
            raise ValueError(f"战斗核心未登记资源：{resource }")
        return definition

    def _percent(
        self, fighter: Fighter, attribute: str, default: float | None = None
    ) -> float:
        """读一个百分比属性的比值；基准与口径见 `models.attribute_ratio`。

        与旧实现的两点不同：基准从**属性自己的 `默认值`** 来（不再由调用点写 `1 + …`
        去补），以及 `治疗效果` / `护盾强度` 的专用读法 `_attribute_ratio` 被并入这里——
        它们本来就是「加成口径、基准 100」，不该有两套读法。
        """

        baseline = (
            self._attribute_defaults.get(attribute, 0.0)
            if default is None
            else float(default) * 100.0
        )
        return fighter.value(attribute, baseline) / 100.0

    def _element_multiplier(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
    ) -> float:
        composition = effect.get("属性构成")
        if not composition:
            return 1.0, ""
            # 属性构成会随继承来源被复制到临时效果节点。按效果身份缓存会保留每次
            # 临时节点及其整棵定义；按标量构成复用只需保留实际出现过的配比。
        composition_key = (
            tuple(composition.items()) if type(composition) is dict else None
        )
        standard = composition_key is not None and all(
            type(key) is str and type(value) in (int, float)
            for key, value in composition_key
        )
        cached = (
            context.element_composition_cache.get(composition_key) if standard else None
        )
        if cached is None:
            values = {
                str(key): float(value) for key, value in dict(composition).items()
            }
            cached = (values, tuple(values.items()))
            if standard:
                context.element_composition_cache[composition_key] = cached
        values, composition_signature = cached
        if not values or "无相" in values and len(values) == 1:
            # 无相不再是恒 1.0：它读规则里的「倍率.无相」（委托方口径）。
            return (
                float(self.catalog.five_elements.get("倍率", {}).get("无相", 1.0)),
                "",
            )
        source_root = source.five_elements
        target_root = target.five_elements
        rules = self.catalog.five_elements
        signature = (
            composition_signature,
            tuple(source_root.items()),
            tuple(target_root.items()),
        )
        pair = context.element_multiplier_cache.get(signature)
        multipliers = rules.get("倍率", {})
        if pair is None:
            generating = self._element_generating
            overcoming = self._element_overcoming
            root_rules = rules.get("根性倍率", {})
            root_score = (
                sum(
                    source_root[element] * weight
                    for element, weight in values.items()
                    if element in source_root
                )
                / 100.0
            )
            root_multiplier = max(
                float(root_rules.get("最低", 0.9)),
                min(
                    float(root_rules.get("最高", 1.4)),
                    1.0
                    + (root_score - float(root_rules.get("基准", 20)))
                    * float(root_rules.get("每点修正", 0.005)),
                ),
            )
            multipliers = rules.get("倍率", {})
            # 双份设定：本注释 + 文档/设计/战斗规则总纲.md 第 18 条。
            # 五行关系倍率：同属性 1.00、相生 1.03、相克 1.15、被克 0.85、无关 1.00；
            # 全无相直接取 0.92；团队相生再乘 1.08。
            # 关系按「主元素 对 对方主属性」判一次：原先的全配对加权平均会把相生相克摊平
            # （实测 48% 挤在 ±5% 里），等于没关系。
            relation_factor = 1.0
            relation_text = ""
            source_main = (
                max(values.items(), key=lambda item: item[1])[0] if values else ""
            )
            target_main = (
                max(target_root.items(), key=lambda item: item[1])[0]
                if target_root
                else ""
            )
            if source_main and target_main and "无相" not in (source_main, target_main):
                if source_main == target_main:
                    relation_factor = float(multipliers.get("同属性", 1.0))
                    relation_text = f"{source_main } 同属"
                elif generating.get(source_main) == target_main:
                    relation_factor = float(multipliers.get("相生", 1.03))
                    relation_text = f"{source_main } 生 {target_main }"
                elif overcoming.get(source_main) == target_main:
                    relation_factor = float(multipliers.get("相克", 1.15))
                    relation_text = f"{source_main } 克 {target_main }"
                elif overcoming.get(target_main) == source_main:
                    relation_factor = float(multipliers.get("被克", 0.85))
                    relation_text = f"{source_main } 被{target_main }克"
                else:
                    relation_factor = float(multipliers.get("无关", 1.0))
            result = root_multiplier * relation_factor
            context.element_multiplier_cache[signature] = (result, relation_text)
            pair = (result, relation_text)
        result, relation_text = pair
        for element in values:
            if source.team_synergy.pop(element, 0):
                result *= float(multipliers.get("团队相生", 1.08))
                break
        return result, relation_text

    def _mark_team_synergy(
        self, context: BattleContext, source: Fighter, effect: Mapping[str, Any]
    ) -> None:
        composition = effect.get("属性构成") or {}
        generating = self._element_generating
        elements = [
            generating[element] for element in composition if element in generating
        ]
        if not elements:
            return
        element = elements[0]
        for ally in context.allies_of(source, alive=None):
            if ally is source or ally.team_synergy:
                continue
            ally.team_synergy[element] = 1

    def _ability_consume_resource(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        resource = str(effect.get("资源") or "精神")
        changed = False
        for destination in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            amount = max(
                0.0,
                self._resolve_value(
                    context,
                    effect.get("数值"),
                    source,
                    destination,
                    kwargs.get("event_amount", 0),
                    kwargs.get("event_values") or {},
                )
                * multiplier,
            )
            before, _ = self._resource_values(destination, resource)
            frame = self._dispatch_event(
                context,
                kind="资源消耗前",
                source=source,
                target=destination,
                amount=amount,
                values={"资源": resource, "变化前数值": before},
                tags=("消耗", resource),
            )
            destination = frame.target
            before, _ = self._resource_values(destination, resource)
            if frame.cancelled or (
                before < frame.amount and effect.get("不足时是否失败", True)
            ):
                return False
            applied = min(before, max(0.0, frame.amount))
            was_alive = destination.alive
            self._set_resource(destination, resource, before - applied)
            values = {
                "资源": resource,
                "变化前数值": before,
                "变化后数值": before - applied,
                "实际数值": applied,
            }
            self._dispatch_event(
                context,
                kind="资源消耗后",
                source=source,
                target=destination,
                amount=applied,
                values=values,
                tags=(*frame.tags, "消耗", resource),
            )
            self._dispatch_event(
                context,
                kind="资源变化后",
                source=source,
                target=destination,
                amount=-applied,
                values=values,
                tags=(*frame.tags, "减少", resource),
            )
            self._report_defeat(context, source=source, target=destination, amount=applied,
                                values=values, tags=("消耗", resource), was_alive=was_alive)
            changed = changed or applied > 0
        return changed

    def _ability_pay_cost(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        kind = str(effect.get("代价类型") or "资源")
        if kind == "资源":
            return self._ability_consume_resource(
                context, source, target, effect, multiplier, **kwargs
            )
        if kind == "状态层数":
            # 以状态层数为代价：方向写死在数据里（减少 + 不足即失败），不再靠
            # `consume=` 位置参数告诉执行器「这次是消耗」。
            value = {**effect, "方式": "减少", "不足时是否失败": True}
            return self._ability_modify_status_stacks(
                context, source, target, value, multiplier
            )
        if kind == "行动条":
            value = {**effect, "方式": "减少"}
            return self._ability_modify_action_progress(
                context, source, target, value, multiplier, cost=True
            )
        if kind == "技能冷却":
            value = {**effect, "方式": "增加"}
            return self._ability_modify_cooldown(
                context, source, target, value, multiplier
            )
        raise ValueError(f"未知代价类型：{kind }")

    def _ability_set_resource(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        resource = str(effect.get("资源") or "血气")
        changed = False
        for destination in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            before, maximum = self._resource_values(destination, resource)
            value = (
                self._resolve_value(
                    context,
                    effect.get("数值"),
                    source,
                    destination,
                    kwargs.get("event_amount", 0),
                    kwargs.get("event_values") or {},
                )
                * multiplier
            )
            after = self._clamp(value, 0, maximum)
            was_alive = destination.alive
            self._set_resource(destination, resource, after)
            self._record_direct_resource_change(context, source, destination, resource,
                                                before, after, "设置", was_alive)
            changed = changed or before != after
        return changed

    def _ability_transfer_resource(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        donors = self._select_targets(context, source, target, effect.get("来源目标"))
        receivers = self._select_targets(
            context, source, target, effect.get("接收目标")
        )
        if not donors or not receivers:
            return False
        donor, receiver = donors[0], receivers[0]
        source_resource = str(effect.get("来源资源") or "血气")
        target_resource = str(effect.get("接收资源") or source_resource)
        if donor is receiver and source_resource == target_resource:
            return False
        amount = max(
            0.0,
            self._resolve_value(
                context,
                effect.get("数值"),
                source,
                donor,
                kwargs.get("event_amount", 0),
                kwargs.get("event_values") or {},
            )
            * multiplier,
        )
        before, _ = self._resource_values(donor, source_resource)
        if before < amount and effect.get("不足时是否失败", True):
            return False
        paid = min(before, amount)
        receiver_before, receiver_max = self._resource_values(receiver, target_resource)
        applied = min(max(0.0, receiver_max - receiver_before), paid)
        donor_alive, receiver_alive = donor.alive, receiver.alive
        self._set_resource(donor, source_resource, before - paid)
        self._set_resource(receiver, target_resource, receiver_before + applied)
        self._record_direct_resource_change(context, source, donor, source_resource,
                                            before, before - paid, "转移资源", donor_alive)
        self._record_direct_resource_change(context, source, receiver, target_resource,
                                            receiver_before, receiver_before + applied,
                                            "转移资源", receiver_alive)
        return paid > 0

    def _record_direct_resource_change(self, context, source, target, resource,
                                       before, after, operation, was_alive):
        if before == after:
            return
        values = {"资源": resource, "变化前数值": before, "变化后数值": after,
                  "实际数值": abs(after - before)}
        self._dispatch_event(context, kind="资源变化后", source=source, target=target,
                             amount=after - before, values=values,
                             tags=(operation, resource, "增加" if after > before else "减少"))
        self._report_defeat(context, source=source, target=target, amount=max(0, before - after),
                            values=values, tags=(operation, resource), was_alive=was_alive)

    @staticmethod
    def _stackable_status(destination, definition, source_id, instance):
        """添加、复制、转移与控制容量检查共用同一叠加作用域。"""
        return next((
            item for item in destination.statuses.named(str(definition.get("名称") or ""))
            if (definition.get("允许跨构筑", False) or not instance
                or not item.build_instance or instance == item.build_instance)
            and (definition.get("叠加范围", "同名共享") == "同名共享"
                 or item.source == source_id)
        ), None)

    def _normalize_control_status(self, definition: dict[str, Any]) -> None:
        kind = str(definition.get("控制类型") or "")
        if not kind:
            return
        rule = self.catalog.action_rules.get("公共控制", {}).get(kind)
        if rule is None or rule.get("即时"):
            raise ValueError(f"未知持续控制类型：{kind}")
        allowed_attributes = set(rule.get("属性", ()))
        for field in ("属性", "百分比属性"):
            values = definition.get(field, {})
            if set(values) - allowed_attributes or any(float(v) >= 0 for v in values.values()):
                raise ValueError(f"公共控制{kind}只能携带自身的负面属性参数")
        definition.update({
            "名称": rule["名称"], "类别": "负面", "是否控制": True,
            "行动限制": list(rule.get("行动限制", ())),
            "允许跨构筑": True, "叠加范围": "同名共享",
            "层数": 1, "层数上限": 1, "重复方式": "刷新持续",
        })

    def _control_failure(self, context, source, destination, definition, *,
                         persistent=False, existing=None):
        if persistent and existing is None:
            limit = int(destination.battle_profile.get("同时承受控制上限", 0))
            if limit and sum(s.is_control for s in destination.statuses) >= limit:
                return "控制承载已满"
        chance = self._clamp(
            float(definition.get("控制基础命中率", 100)) / 100.0
            + self._percent(source, "控制命中率")
            - self._percent(destination, "控制抵抗率"), 0.0, 1.0,
        )
        return "" if self._judgement(context, "控制", chance) else "控制抵抗"

    def _instant_control_target(self, context, source, target, kind):
        rule = self.catalog.action_rules.get("公共控制", {}).get(kind)
        if rule is None or not rule.get("即时"):
            raise ValueError(f"未知即时控制类型：{kind}")
        definition = {"名称": kind, "控制类型": kind, "是否控制": True}
        frame = self._dispatch_event(
            context, kind="添加状态前", source=source, target=target,
            values={"状态": kind, "状态定义": definition}, tags=("控制",),
        )
        destination = frame.target
        failure = "被取消" if frame.cancelled else self._control_failure(
            context, source, destination, definition,
        )
        if failure:
            self._dispatch_event(
                context, kind="添加状态失败后", source=source, target=destination,
                values={"状态": kind, "原因": failure}, tags=("控制",),
            )
            return None
        return destination

    def _ability_add_status(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        preserve_source: bool = False,
        event_tags: tuple[str, ...] = (),
        **_,
    ) -> bool:
        changed = False
        destinations, falloff = self._group_damage_targets(
            effect, self._select_targets(context, source, target, effect.get("目标"))
        )
        for index, destination in enumerate(destinations):
            target_multiplier = falloff ** index
            original = effect.get("状态")
            cached = context.definition_copy_cache.get(id(original))
            if cached is None or cached[0] is not original:
                cached = (original, compile_definition_copy(dict(original or {})))
                context.definition_copy_cache[id(original)] = cached
            definition = cached[1]()
            self._normalize_control_status(definition)
            frame = self._dispatch_event(
                context,
                kind="添加状态前",
                source=source,
                target=destination,
                values={"状态": definition.get("名称", ""), "状态定义": definition},
                tags=event_tags,
            )
            destination = frame.target
            failure = "被取消" if frame.cancelled else ""
            is_control = (bool(definition.get("是否控制", False))
                          or bool(definition.get("行动限制")) or "控制" in frame.tags)
            definition["是否控制"] = is_control
            if not failure and is_control:
                instance = (str(definition.get("构筑实例") or "") if preserve_source
                            else self._build_instance(context, definition))
                existing_control = self._stackable_status(
                    destination, definition,
                    str(definition.get("来源") or "") if preserve_source else source.id,
                    instance,
                )
                failure = self._control_failure(
                    context, source, destination, definition,
                    persistent=True, existing=existing_control,
                )
            if failure:
                self._dispatch_event(
                    context,
                    kind="添加状态失败后",
                    source=source,
                    target=destination,
                    values={"状态": str(definition.get("名称") or ""), "原因": failure},
                    tags=tuple(frame.tags),
                )
                continue
            if not preserve_source:
                definition["来源"] = source.id
                definition["来源名称"] = source.name
                definition["来源能力"] = context.current_ability
                definition["构筑实例"] = self._build_instance(context, definition)
            definition["属性"] = {
                str(k): float(v) * multiplier
                for k, v in dict(definition.get("属性") or {}).items()
            }
            if str(definition.get("持续单位") or "状态承受者行动") != "整场战斗":
                duration = max(1, int(definition.get("剩余行动", 1)))
                if is_control:
                    duration = max(
                        1,
                        math.ceil(
                            duration
                            * (
                                1.0
                                - self._clamp(
                                    self._percent(destination, "韧性"), 0.0, 0.9
                                )
                            )
                        ),
                    )
                duration = max(1, math.ceil(duration * target_multiplier))
                duration_limit = (
                    int(destination.battle_profile.get("控制持续上限", 0)) if is_control else 0
                )
                definition["剩余行动"] = (
                    min(duration, duration_limit) if duration_limit else duration
                )
            template = context.status_definition_cache.get(id(original))
            status = None
            if (
                template is not None
                and template[0] is original
                and template[1] == definition
                and same_definition(template[1], definition)
            ):
                fields = template[2]
            else:
                status = StatusState.from_dict(definition)
                fields = (
                    status.__dict__
                    if type(status) is StatusState
                    else {
                        key: getattr(status, key)
                        for key in (
                            "name",
                            "build_instance",
                            "stacks",
                            "remaining_turns",
                        )
                    }
                )
                if type(status) is StatusState:
                    context.status_definition_cache[id(original)] = (
                        original,
                        copy.deepcopy(definition),
                        copy.deepcopy(status.__dict__),
                    )
            existing = self._stackable_status(
                destination, definition, str(definition["来源"]), fields["build_instance"]
            )
            mode = str(definition.get("重复方式") or "刷新持续")
            previous_status = (
                None
                if existing is None
                else (existing.stacks, existing.remaining_turns)
            )
            if existing is None:
                if status is None:
                    status = StatusState.__new__(StatusState)
                    fields = fields.copy()
                    fields["modifiers"] = ModifierMap(fields["modifiers"])
                    fields["values"] = copy_value(fields["values"])
                    fields["listeners"] = tuple(
                        copy_value(item) for item in fields["listeners"]
                    )
                    status.__dict__.update(fields)
                destination.statuses.append(status)
                self._sync_derived_attack(destination)
                self._mark_listeners_dirty_for_status(context, status)
            elif mode == "不叠加":
                continue
            elif mode == "增加层数":
                existing.stacks = min(
                    existing.max_stacks, existing.stacks + fields["stacks"]
                )
            elif mode == "增加层数并刷新":
                existing.stacks = min(
                    existing.max_stacks, existing.stacks + fields["stacks"]
                )
                existing.remaining_turns = max(
                    existing.remaining_turns, fields["remaining_turns"]
                )
            elif mode == "延长持续":
                existing.remaining_turns += fields["remaining_turns"]
            else:
                existing.remaining_turns = max(
                    existing.remaining_turns, fields["remaining_turns"]
                )
            if existing is not None and existing.control_type:
                # 公共控制同类只留一份；数值取较强削弱，持续取较长，避免弱效果覆盖强效果。
                for key, amount in definition.get("属性", {}).items():
                    existing.modifiers[key] = min(existing.modifiers.get(key, 0), amount)
                for key, amount in definition.get("百分比属性", {}).items():
                    existing.percentage_modifiers[key] = min(
                        existing.percentage_modifiers.get(key, 0), amount
                    )
            applied_status = status if existing is None else existing
            if existing is not None:
                self._sync_derived_attack(destination)
            self._dispatch_event(
                context,
                kind="添加状态后",
                source=source,
                target=destination,
                values={
                    "状态": applied_status.name,
                    "状态类别": applied_status.category,
                    "状态层数": applied_status.stacks,
                    "剩余行动": applied_status.remaining_turns,
                    "持续单位": applied_status.duration_unit,
                    "来源名称": applied_status.source_name,
                },
                capture=(
                    context.event_capture_filter is None
                    or previous_status
                    != (applied_status.stacks, applied_status.remaining_turns)
                ),
            )
            changed = True
        return changed

    def _matching_statuses(
        self, context: BattleContext, fighter: Fighter, selector: Mapping[str, Any]
    ) -> list[StatusState]:
        name = str(selector.get("名称") or "")
        category = str(selector.get("分类") or "")
        allow_cross_build = bool(selector.get("允许跨构筑", False))
        current_instance = self._build_instance(context, selector)
        # 名称索引已就绪时只检查同名状态；索引失效时沿用扫描，
        # 避免仅为一次状态选择重建属性、规则索引及订阅关系。
        candidates = (
            fighter.statuses.name_index.get(name, ())
            if name and fighter.statuses.modifier_index is not None
            else fighter.statuses
        )
        values = [
            status
            for status in candidates
            if (not name or status.name == name)
            and (not category or status.category == category)
            and (
                allow_cross_build
                or bool(status.control_type)
                or not current_instance
                or not status.build_instance
                or status.build_instance == current_instance
            )
        ]
        order = str(selector.get("排序") or "获得顺序")
        if order == "层数从高到低":
            values.sort(key=lambda item: item.stacks, reverse=True)
        elif order == "剩余行动从少到多":
            values.sort(key=lambda item: item.remaining_turns)
        if not selector.get("选择全部", False):
            values = values[: max(1, int(selector.get("数量", 1)))]
        return values

    def _select_statuses(
        self, context: BattleContext, source: Fighter, target: Fighter, value: object
    ) -> list[tuple[Fighter, StatusState]]:
        if not isinstance(value, Mapping):
            return []
        node = self.catalog.parse_node(value)
        if node.executor != "选择状态":
            raise ValueError("状态字段必须使用选择状态")
        result = []
        for fighter in self._select_targets(context, source, target, value.get("目标")):
            result.extend(
                (fighter, status)
                for status in self._matching_statuses(context, fighter, value)
            )
        return result

    def _ability_remove_status(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        pairs = self._select_statuses(context, source, target, effect.get("状态"))
        removed = False
        for owner, status in pairs:
            frame = self._dispatch_event(
                context,
                kind="移除状态前",
                source=source,
                target=owner,
                values={"状态": status.name, "状态层数": status.stacks},
            )
            if frame.cancelled:
                continue
            if status in owner.statuses:
                owner.statuses.remove(status)
                self._sync_derived_attack(owner)
                self._mark_listeners_dirty_for_status(context, status)
                self._dispatch_event(
                    context,
                    kind="移除状态后",
                    source=source,
                    target=owner,
                    values={"状态": status.name, "状态层数": status.stacks},
                )
                removed = True
        return removed

    def _ability_modify_status_stacks(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        """改状态层数。方向由 `方式` 决定（`增加` / `减少`），没有第二个开关。

        曾经这里还认一个 `consume=True` 位置参数和 `数值` 字段名兜底——那是
        `增加状态层数` / `消耗状态层数` 两个能力名共用一个执行器时留下的：方向既能
        由能力名决定、又能由 `方式` 决定，还能由 `consume` 决定。现在只有 `方式`。
        """

        pairs = self._select_statuses(context, source, target, effect.get("状态"))
        amount = max(0, int(float(effect.get("层数", 1)) * multiplier))
        if not pairs:
            return False
        consume = str(effect.get("方式") or "增加") == "减少"
        for owner, status in pairs:
            before = status.stacks
            if consume:
                if before < amount and effect.get("不足时是否失败", True):
                    return False
                status.stacks = max(0, before - amount)
            else:
                status.stacks = min(status.max_stacks, before + amount)
            if status.stacks <= 0 and status in owner.statuses:
                owner.statuses.remove(status)
                self._sync_derived_attack(owner)
                self._mark_listeners_dirty_for_status(context, status)
            elif status in owner.statuses:
                self._sync_derived_attack(owner)
            self._dispatch_event(
                context,
                kind="状态层数变化后",
                source=source,
                target=owner,
                values={
                    "状态": status.name,
                    "变化前数值": before,
                    "变化后数值": status.stacks,
                },
            )
            if status.stacks <= 0:
                self._dispatch_event(context, kind="移除状态后", source=source, target=owner,
                    values={"状态": status.name, "状态层数": 0, "原因": "层数耗尽"})
        return True

    def _ability_modify_status_duration(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        pairs = self._select_statuses(context, source, target, effect.get("状态"))
        amount = max(0, int(float(effect.get("持续数值", 1)) * multiplier))
        mode = str(effect.get("方式") or "增加")
        changed = False
        for owner, status in pairs:
            if status.duration_unit == "整场战斗":
                continue
            before = status.remaining_turns
            status.remaining_turns = max(
                0, before + (amount if mode == "增加" else -amount)
            )
            changed = changed or status.remaining_turns != before
            if status.remaining_turns == 0 and status in owner.statuses:
                owner.statuses.remove(status)
                self._sync_derived_attack(owner)
                self._mark_listeners_dirty_for_status(context, status)
                self._dispatch_event(context, kind="移除状态后", source=source, target=owner,
                    values={"状态": status.name, "状态层数": status.stacks, "原因": "到期"})
        return changed

    def _ability_copy_status(
        self, context: BattleContext, source: Fighter, target: Fighter,
        effect: Mapping[str, Any], multiplier: float, **_,
    ) -> bool:
        pairs = self._select_statuses(context, source, target, effect.get("状态"))
        receivers = self._select_targets(context, source, target, effect.get("接收目标"))
        changed = False
        for _, status in pairs:
            for receiver in receivers:
                changed = self._ability_add_status(
                    context, source, receiver,
                    {"状态": status.to_dict(), "目标": {"能力": "选择目标", "范围": "当前目标"}},
                    1.0, preserve_source=True, event_tags=("复制",),
                ) or changed
        return changed

    def _ability_transfer_status(
        self, context: BattleContext, source: Fighter, target: Fighter,
        effect: Mapping[str, Any], multiplier: float, **_,
    ) -> bool:
        pairs = self._select_statuses(context, source, target, effect.get("状态"))
        receivers = self._select_targets(context, source, target, effect.get("接收目标"))
        if not receivers:
            return False
        moved = False
        for owner, status in pairs:
            if status not in owner.statuses or receivers[0] is owner:
                continue
            # 接收失败时，来源状态完整保留；成功后才发来源的移除事件。
            received = self._ability_add_status(
                context, source, receivers[0],
                {"状态": status.to_dict(), "目标": {"能力": "选择目标", "范围": "当前目标"}},
                1.0, preserve_source=True, event_tags=("转移",),
            )
            if not received:
                continue
            if status in owner.statuses:
                owner.statuses.remove(status)
                self._sync_derived_attack(owner)
                self._mark_listeners_dirty_for_status(context, status)
                self._dispatch_event(context, kind="移除状态后", source=source, target=owner,
                    values={"状态": status.name, "状态层数": status.stacks, "原因": "转移"})
            moved = True
        return moved

    def _ability_modify_action_progress(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        cost: bool = False,
        **_,
    ) -> bool:
        base_amount = max(0.0, float(effect.get("数值", 0)) * multiplier) / 100.0
        mode = str(effect.get("方式") or "增加")
        control = str(effect.get("控制类型") or "")
        if control and mode != "增加":
            raise ValueError("推条控制必须使用延后方式")
        changed = False
        for destination in self._select_targets(context, source, target, effect.get("目标")):
            amount = base_amount
            if control:
                destination = self._instant_control_target(context, source, destination, control)
                if destination is None:
                    continue
                rule = self.catalog.action_rules["公共控制"][control]
                if rule.get("韧性削减强度"):
                    amount *= 1.0 - self._clamp(self._percent(destination, "韧性"), 0.0, 0.9)
            before = context.action_progress.get(destination.id, 0.0)
            owed = max(0.0, context.action_delay.get(destination.id, 0.0))
            after, delay = before, owed
            if cost:
                # 行动条代价是支出，不是拉条增益。
                if before < amount:
                    return False
                after = before - amount
            elif mode == "增加":
                delay = owed + amount
            elif mode == "设置":
                after = self._clamp(amount, 0.0, 1.0)
            else:
                take = min(owed, amount)
                delay = owed - take
                after = self._clamp(before + amount - take, 0.0, 1.0)
            reported = abs(after - before) + abs(delay - owed)
            context.action_progress[destination.id] = after
            context.action_delay[destination.id] = delay
            self._dispatch_event(context, kind="行动条变化后", source=source, target=destination,
                amount=reported * 100,
                values={"方式": mode, "数值": reported * 100,
                        "变化前数值": before * 100, "变化后数值": after * 100,
                        "延后": delay * 100})
            changed = changed or reported > 0
        return changed

    def _ability_modify_cooldown(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        mode = str(effect.get("方式") or "减少")
        amount = max(0, int(float(effect.get("数值", 0)) * multiplier))
        changed = False
        for fighter in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            for key in self._select_skills(context, fighter, effect.get("技能")):
                before = fighter.cooldowns.get(key, 0)
                after = (
                    amount
                    if mode == "设置"
                    else (
                        before + amount
                        if mode == "增加"
                        else 0 if mode == "清空" else max(0, before - amount)
                    )
                )
                self._set_skill_cooldown(fighter, key, after)
                skill = self._skill_by_key(fighter, key)
                self._dispatch_event(
                    context,
                    kind="技能冷却变化后",
                    source=source,
                    target=fighter,
                    amount=after - before,
                    values={
                        "技能": skill.name if skill else key,
                        "技能键": key,
                        "变化前数值": before,
                        "变化后数值": after,
                    },
                )
                if before > 0 and after == 0:
                    self._dispatch_event(
                        context,
                        kind="技能冷却完成后",
                        source=source,
                        target=fighter,
                        values={"技能": skill.name if skill else key, "技能键": key},
                    )
                changed = changed or before != after
        return changed

    def _ability_modify_counter(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        static = context.ability_static_cache.get(id(effect))
        if static is None or static[0] is not effect:
            static = (
                effect,
                str(effect.get("计量") or ""),
                str(effect.get("方式") or "增加"),
                float(effect.get("初始值", 0)),
                bool(effect.get("不足时是否失败", True)),
                float(effect.get("最低值", 0)),
                float(effect.get("最高值", 100)),
            )
            context.ability_static_cache[id(effect)] = static
        _, name, mode, initial, insufficient_fails, minimum, maximum = static
        instance = self._build_instance(context, effect)
        amount = (
            self._resolve_value(
                context,
                effect.get("数值", 0),
                source,
                target,
                kwargs.get("event_amount", 0),
                kwargs.get("event_values") or {},
            )
            * multiplier
        )
        changed = False
        for fighter in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            key = (fighter.id, instance, name)
            before = context.ability_counters.get(key, initial)
            if mode == "减少" and before < amount and insufficient_fails:
                return False
            after = (
                amount
                if mode == "设置"
                else (
                    0
                    if mode == "清空"
                    else before + amount if mode == "增加" else before - amount
                )
            )
            after = self._clamp(after, minimum, maximum)
            context.ability_counters[key] = after
            changed = changed or before != after
            if after >= maximum and before < maximum:
                self._dispatch_event(
                    context,
                    kind="构筑计量满阶",
                    source=fighter,
                    target=fighter,
                    amount=after,
                    values={"计量": name, "值": after, "上限": maximum},
                    tags=("计量",),
                    record=False,
                )
        return changed

    @staticmethod
    def _build_instance(
        context: BattleContext, node: Mapping[str, Any] | None = None
    ) -> str:
        """解析当前能力所属构筑实例；公共能力保持空作用域。"""

        value = (node or {}).get("构筑实例") if isinstance(node, Mapping) else None
        return str(value or context.current_build_instance or "").strip()

    def _ability_additional_attack(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        destinations = self._select_targets(context, source, target, effect.get("目标"))
        if not destinations:
            return False
        cap = min(
            int(self.catalog.action_rules.get("每次主行动最多追加攻击", 3)),
            int(effect.get("每次主行动最多追加攻击", 3)),
        )
        key = (source.id, "追加攻击")
        count = context.trigger_counts.get(key, 0)
        if count >= cap:
            return False
        context.trigger_counts[key] = count + 1
        destination = destinations[0]
        self._dispatch_event(
            context,
            kind="追加攻击前",
            source=source,
            target=destination,
            values={"行动类型": "追加攻击"},
            tags=("追加攻击",),
        )
        applied = self._deal_attack(
            context,
            source,
            destination,
            max(0.0, float(effect.get("威力倍率", 1)) * multiplier),
            str(effect.get("名称") or "追加攻击"),
            tags=("追加攻击", "派生伤害"),
            allow_followups=False,
        )
        self._dispatch_event(
            context,
            kind="追加攻击后",
            source=source,
            target=destination,
            amount=applied,
            values={"实际数值": applied, "行动类型": "追加攻击"},
            tags=("追加攻击",),
        )
        return True

    def _ability_transfer_damage(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        frame = self._current_event(context)
        if frame.kind not in {"造成伤害前", "受到致命伤害"}:
            raise ValueError("转移伤害只能修改伤害前或致命伤害事件")
        destinations = self._select_targets(context, source, target, effect.get("目标"))
        if not destinations:
            return False
        amount = min(
            frame.amount,
            max(
                0.0,
                self._resolve_value(
                    context,
                    effect.get("数值"),
                    source,
                    target,
                    kwargs.get("event_amount", 0),
                    kwargs.get("event_values") or {},
                )
                * multiplier,
            ),
        )
        if amount <= 0 or destinations[0] is frame.target or "转移" in frame.tags:
            return False
        remaining_damage = max(0.0, frame.amount - amount)
        frame.facts["当前数值"] = remaining_damage
        self._apply_damage(
            context,
            frame.source,
            destinations[0],
            amount,
            label=str(effect.get("名称") or "转移伤害"),
            damage_form="转移",
            defense_rule="真实",
            resource=str(frame.facts.get("资源") or "血气"),
            can_critical=False,
            can_block=False,
            tags=("转移", "派生伤害"),
        )
        return True

    def _ability_cancel_action(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        if context.cancel_action_used or context.action_checkpoint is None:
            return False
        context.cancel_action_used = True
        context.cancel_action_pending = True
        return True

    def _ability_fatal_guard(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        frame = self._current_event(context, "受到致命伤害")
        key = "保留神魂" if float(frame.facts.get("神魂伤害") or 0) > 0 else "保留血气"
        amount = max(1.0, float(effect.get(key, 1)) * multiplier)
        frame.facts[key] = max(float(frame.facts.get(key, 0)), amount)
        frame.cancelled = True
        return True

    def _ability_revive(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        changed = False
        for fighter in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            if fighter.alive:
                continue
            fighter.active = True
            # 复活是重新排队；旧行动进度与推条债在复活后监听之前清空。
            context.action_progress[fighter.id] = 0.0
            context.action_delay[fighter.id] = 0.0
            context.dead_reported.discard(fighter.id)
            fighter.health = min(fighter.health_max, max(
                1.0,
                fighter.health_max
                * float(effect.get("血气百分比", 10))
                / 100.0
                * multiplier,
            ))
            fighter.spirit = self._clamp(
                fighter.spirit_max * float(effect.get("精神百分比", 0)) / 100.0 * multiplier,
                0.0, fighter.spirit_max,
            )
            fighter.soul = min(fighter.soul_max, max(
                0.0,
                fighter.soul_max
                * float(effect.get("血气百分比", 10))
                / 100.0
                * multiplier,
            ))
            self._dispatch_event(
                context,
                kind="复活后",
                source=source,
                target=fighter,
                amount=fighter.health,
                values={
                    "实际数值": fighter.health,
                    "神魂实际数值": fighter.soul,
                    "精神实际数值": fighter.spirit,
                },
            )
            changed = True
        return changed

    def _ability_modify_event_value(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        frame = self._current_event(context)
        if not self._event_mutation_allowed(frame, "当前数值"):
            return False
        amount = (
            self._resolve_value(
                context,
                effect.get("数值"),
                source,
                target,
                kwargs.get("event_amount", frame.amount),
                frame.facts,
            )
            * multiplier
        )
        mode = str(effect.get("方式") or "设置")
        frame.facts["当前数值"] = max(
            0.0,
            (
                amount
                if mode == "设置"
                else (
                    frame.amount + amount
                    if mode == "增加"
                    else (
                        frame.amount - amount
                        if mode == "减少"
                        else frame.amount * amount / 100.0
                    )
                )
            ),
        )
        return True

    def _ability_modify_event_target(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        frame = self._current_event(context)
        if not self._event_mutation_allowed(frame, "目标"):
            return False
        values = self._select_targets(context, source, target, effect.get("目标"))
        if not values:
            return False
        frame.target = values[0]
        frame.facts["承受者"] = values[0].id
        return True

    def _ability_modify_event_tags(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del source, target, multiplier
        frame = self._current_event(context)
        if not self._event_mutation_allowed(frame, "事件标签"):
            return False
        values = {str(value) for value in effect.get("事件标签") or ()}
        mode = str(effect.get("方式") or "添加")
        frame.tags = (
            values
            if mode == "设置"
            else frame.tags - values if mode == "移除" else frame.tags | values
        )
        frame.facts["事件标签"] = sorted(frame.tags)
        return True

    def _ability_cancel_event(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del source, target, effect, multiplier
        frame = self._current_event(context)
        if not self._event_mutation_allowed(frame, "取消"):
            return False
        frame.cancelled = True
        frame.facts["已取消"] = True
        return True

    def _ability_trigger_skill(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        limit = int(
            self.catalog.action_rules.get("触发技能嵌套上限", self.MAX_TRIGGERED_SKILLS)
        )
        if context.triggered_skill_depth >= limit:
            context.event("响应跳过", source, target, "触发技能嵌套达到上限，跳过本次效果",
                values={"原因": "触发技能嵌套达到上限"}, dispatch=False)
            return False
        selected = self._select_skills(context, source, effect.get("技能"))
        if not selected:
            return False
        destinations = self._select_targets(
            context, source, target, effect.get("目标")
        )
        if not destinations:
            return False
        context.triggered_skill_depth += 1
        try:
            return self._cast_skill(
                context,
                source,
                destinations[0],
                self._skill_by_key(source, selected[0]),
                triggered=True,
                ignore_cost=bool(effect.get("忽略代价", False)),
                ignore_cooldown=bool(effect.get("忽略冷却", False)),
                # 触发动作没有数值字段；技能效果只读取被触发实例自身倍率。
                multiplier=1.0,
            )
        finally:
            context.triggered_skill_depth -= 1

    def _ability_record_fact(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        owners = (
            self._select_targets(context, source, target, effect.get("归属"))
            if effect.get("归属") is not None
            else [source]
        )
        name = str(effect.get("名称") or "")
        value = self._resolve_any(
            context,
            effect.get("值"),
            source,
            target,
            kwargs.get("event_amount", 0),
            kwargs.get("event_values") or {},
        )
        mode = str(effect.get("方式") or "追加")
        limit = max(1, int(effect.get("保留数量", 1)))
        for owner in owners:
            key = (owner.id, name)
            values = context.records.setdefault(key, [])
            if mode == "清空":
                values.clear()
            elif mode == "覆盖":
                values[:] = [copy.deepcopy(value)]
            elif mode == "累加":
                values[:] = [
                    float(values[-1] if values else 0) + float(value) * multiplier
                ]
            else:
                values.append(copy.deepcopy(value))
                del values[:-limit]
        return True

    def _ability_modify_relation(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        left = self._select_targets(context, source, target, effect.get("一方")) or [
            source
        ]
        right = self._select_targets(context, source, target, effect.get("另一方")) or [
            target
        ]
        name = str(effect.get("名称") or "关联")
        mode = str(effect.get("方式") or "建立")
        before = len(context.relations)
        if mode == "解除":
            context.relations[:] = [
                item
                for item in context.relations
                if not (
                    item["名称"] == name
                    and {item["一方"], item["另一方"]} == {left[0].id, right[0].id}
                )
            ]
        else:
            context.relations.append(
                {
                    "名称": name,
                    "一方": left[0].id,
                    "另一方": right[0].id,
                    "记录": copy.deepcopy(dict(effect.get("记录") or {})),
                }
            )
        self._dispatch_event(
            context,
            kind="关联变化后",
            source=source,
            target=right[0],
            values={"关联": name, "方式": mode},
        )
        return before != len(context.relations)

    def _ability_modify_skill(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        changed = False
        for fighter in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            for key in self._select_skills(context, fighter, effect.get("技能")):
                skill = self._skill_by_key(fighter, key)
                if skill is None:
                    continue
                field = str(effect.get("字段") or "")
                mode = str(effect.get("方式") or "设置")
                value = effect.get("值")
                attr = {
                    "名称": "name",
                    "精神消耗": "spirit_cost",
                    "冷却行动": "cooldown_actions",
                    "释放顺序": "release_order",
                    "威力倍率": "multiplier",
                    "禁用": "disabled",
                    "目标标签": "tags",
                    "效果": "effects",
                }.get(field)
                if attr is None:
                    raise ValueError(f"技能字段不能修改：{field }")
                before = getattr(skill, attr)
                if isinstance(before, (int, float)) and not isinstance(before, bool):
                    numeric = float(value) * multiplier
                    after = (
                        numeric
                        if mode == "设置"
                        else before + numeric if mode == "增加" else before - numeric
                    )
                    if isinstance(before, int):
                        after = int(after)
                elif attr in {"tags", "effects"}:
                    values = tuple(copy.deepcopy(value or ()))
                    after = values if mode == "设置" else (*before, *values)
                else:
                    after = bool(value) if attr == "disabled" else str(value)
                setattr(skill, attr, after)
                self._dispatch_event(
                    context,
                    kind="技能变化后",
                    source=source,
                    target=fighter,
                    values={
                        "技能": skill.name,
                        "技能键": key,
                        "字段": field,
                        "变化前数值": before,
                        "变化后数值": after,
                    },
                )
                changed = True
        return changed

    def _ability_copy_skill(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        sources = self._select_targets(context, source, target, effect.get("来源目标"))
        receivers = self._select_targets(
            context, source, target, effect.get("接收目标")
        )
        if not sources or not receivers:
            return False
        keys = self._select_skills(context, sources[0], effect.get("技能"))
        if not keys:
            return False
        original = self._skill_by_key(sources[0], keys[0])
        receiver = receivers[0]
        copied = original.clone(
            key=f"复制:{receiver .id }:{len (receiver .skills )}:{original .key }",
            name=str(effect.get("名称") or original.name),
        )
        copied.multiplier *= multiplier
        receiver.skills.append(copied)
        return True

    def _ability_modify_intent(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        intent = context.action_intent
        if intent is None:
            return False
        control = str(effect.get("控制类型") or "")
        if control and str(effect.get("字段")) != "取消":
            raise ValueError("打断控制只能取消当前行动")
        if control:
            actor = context.fighter_by_id(intent.actor_id)
            if actor is None:
                return False
            admitted = self._instant_control_target(context, source, actor, control)
            if admitted is not actor:
                return False
        field = str(effect.get("字段") or "目标")
        if field == "取消":
            intent.cancelled = True
        elif field == "行动":
            intent.action = str(effect.get("值") or "普通攻击")
        elif field == "目标":
            values = self._select_targets(context, source, target, effect.get("目标"))
            if not values:
                return False
            intent.target_combatant_id = values[0].id
        elif field == "技能":
            skills = self._select_skills(context, source, effect.get("技能"))
            if not skills:
                return False
            intent.skill_key = skills[0]
            intent.action = "技能"
        else:
            raise ValueError(f"未知行动意图字段：{field }")
        if context.event_stack and context.event_stack[-1].kind == "行动决策前":
            frame = context.event_stack[-1]
            frame.cancelled = intent.cancelled
            frame.facts.update(
                {
                    "行动类型": intent.action,
                    "技能键": intent.skill_key,
                    "目标ID": intent.target_combatant_id,
                }
            )
            selected_target = context.fighter_by_id(intent.target_combatant_id)
            if selected_target is not None:
                frame.target = selected_target
        self._dispatch_event(
            context,
            kind="行动意图变化后",
            source=source,
            target=target,
            values={
                "字段": field,
                "行动": intent.action,
                "技能键": intent.skill_key,
                "目标ID": intent.target_combatant_id,
            },
        )
        return True

    def _ability_transform_event(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        frame = self._current_event(context)
        destination = str(effect.get("事件") or "")
        self.catalog.require_event(destination)
        if frame is None:
            return False
            # 转化只在三种「资源到手之前」的事件之间有共同结算语义。**不合法就拒绝这次转化
            # 并留痕，不抛错**：同一个能力在别的上下文里可能合法（效果会被保存后回放，
            # 回放时的当前事件与声明时不同），一条录下来的效果回放到别的时点，不该把整场
            # 战斗炸掉。与「事件链到顶不再往下触发」同一口径。
        if not self._event_mutation_allowed(frame, "类型"):
            return False
        transformable = self._transformable_events()
        if frame.kind not in transformable or destination not in transformable:
            self._refuse_event_mutation(
                frame, f"{frame .kind } 不能转化为 {destination }"
            )
            return False
        frame.transformed_kind = destination
        self._dispatch_event(
            context,
            kind="事件转化后",
            source=source,
            target=target,
            values={"原事件": frame.kind, "新事件": destination},
        )
        return True

    @staticmethod
    def _transformable_events() -> frozenset[str]:
        """可以互相转化的三种事件：都在「资源还没到手」之前，语义可换。"""

        return frozenset({"恢复前", "获得护盾前", "资源恢复前"})

    def _ability_modify_judgement(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        # 写了 `目标` 才限定「只改这些人的判定」；不写 = 全局（战场环境就是这么用的）。
        scope_ids = ()
        if isinstance(effect.get("目标"), Mapping):
            scope_ids = tuple(
                str(value.id)
                for value in self._select_targets(
                    context, source, target, effect.get("目标")
                )
            )
        kind = str(effect.get("判定") or "任意")
        # 战场环境的无目标覆盖是真正的全局规则；普通能力的不带目标覆盖只作用于施术者自己。
        field = context.field
        global_override = bool(
            field is not None
            and source is field.source
            and context.current_ability == field.stage.name
        )
        context.judgement_overrides.setdefault(kind, []).append(
            {
                "方式": str(effect.get("方式") or "必定成功"),
                "次数": max(1, int(effect.get("次数", 1))),
                "来源": source.id,
                "限定": scope_ids,
                "全局": global_override,
            }
        )
        return True

    def _ability_modify_battle_rule(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del target, multiplier
        name = str(effect.get("名称") or "")
        mode = str(effect.get("方式") or "添加")
        if mode == "移除":
            before = len(context.battle_rules)
            context.battle_rules[:] = [
                rule
                for rule in context.battle_rules
                if str(rule.get("名称") or "") != name
            ]
            changed = before != len(context.battle_rules)
            if changed:
                context.mark_listener_index_dirty()
        else:
            duplicate_mode = str(effect.get("重复处理") or "允许")
            existing = [
                rule
                for rule in context.battle_rules
                if str(rule.get("名称") or "") == name
                and (
                    duplicate_mode != "同源唯一"
                    or (
                        rule.get("来源") == source.id
                        and rule.get("构筑实例", "") == context.current_build_instance
                    )
                )
            ]
            if existing and duplicate_mode in {"拒绝", "已存在则拒绝", "同源唯一"}:
                return False
            definition = copy.deepcopy(dict(effect.get("规则") or {}))
            unknown = set(definition) - {"监听"}
            if unknown:
                raise ValueError(
                    "战场规则存在无执行语义字段：" + "、".join(sorted(unknown))
                )
            context.battle_rule_serial += 1
            context.battle_rules.append(
                {
                    **definition,
                    "运行编号": context.battle_rule_serial,
                    "构筑实例": context.current_build_instance,
                    "名称": name,
                    "来源": source.id,
                    "来源退场时移除": bool(effect.get("来源退场时移除", False)),
                }
            )
            context.mark_listener_index_dirty()
            changed = True
        self._dispatch_event(
            context,
            kind="战场规则变化后",
            source=source,
            target=source,
            values={"规则": name, "方式": mode},
        )
        return changed

    def _ability_save_result(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        name = str(effect.get("名称") or "")
        source_name = str(effect.get("来源") or "上个效果")
        value = (
            context.last_result
            if source_name == "上个效果"
            else self._resolve_any(
                context,
                effect.get("值"),
                source,
                target,
                kwargs.get("event_amount", 0),
                kwargs.get("event_values") or {},
            )
        )
        context.saved_results[name] = copy.deepcopy(value)
        return True

    def _ability_switch_form(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        changed = False
        for fighter in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            name = str(effect.get("形态") or "")
            definition = dict(fighter.forms.get(name) or {})
            for key in ("属性变化", "百分比变化", "替换技能", "保留冷却", "持续行动"):
                if effect.get(key) is not None:
                    definition[key] = effect.get(key)
            switch_limit = int(effect.get("每场战斗最多切换") or 0)
            if not name or fighter.form == name:
                continue
            if switch_limit and fighter.form_switches >= switch_limit:
                continue
            before = fighter.form
            for key, value in fighter.form_modifiers.items():
                fighter.attributes[key] = fighter.attributes.get(key, 0.0) - value
            fighter.form_modifiers = {
                str(key): float(value) * multiplier
                for key, value in dict(definition.get("属性变化") or {}).items()
            }
            for key, value in fighter.form_modifiers.items():
                fighter.attributes[key] = fighter.attributes.get(key, 0.0) + value
            for key, percentage in dict(definition.get("百分比变化") or {}).items():
                base = fighter.attributes.get(key, 0.0)
                delta = base * float(percentage) / 100.0
                fighter.form_modifiers[key] = fighter.form_modifiers.get(key, 0.0) + delta
                fighter.attributes[key] = base + delta
            self._sync_derived_attack(fighter)
                # 形态的**时限**：能力上写了 `持续行动` 就用它，否则看定义里的同名键；
                # 0 表示不自动回（老数据行为不变）。
            limit = effect.get("持续行动")
            if limit is None:
                limit = definition.get("持续行动")
            try:
                fighter.form_remaining = max(0, int(limit or 0))
            except (TypeError, ValueError):
                fighter.form_remaining = 0
            if fighter.base_form_skills is None:
                fighter.base_form_skills = copy_skills(fighter.skills)
            if definition.get("替换技能"):
                fighter.skills = [
                    self._skill_from_definition(fighter, index, value)
                    for index, value in enumerate(definition["替换技能"])
                ]
            else:
                fighter.skills = copy_skills(fighter.base_form_skills)
            if not definition.get("保留冷却", True):
                for key in tuple(fighter.cooldowns):
                    self._set_skill_cooldown(fighter, key, 0)
                fighter.cooldowns.clear()
            fighter.form = name
            fighter.form_switches += 1
            self._dispatch_event(
                context,
                kind="形态切换后",
                source=source,
                target=fighter,
                values={"原形态": before, "形态": name},
            )
            changed = True
        return changed

    def _remove_source_lifetimes(self, context: BattleContext, source: Fighter) -> None:
        for fighter in context.fighters:
            expired = [
                status
                for status in fighter.statuses
                if status.expire_with_source and status.source == source.id
            ]
            for status in expired:
                fighter.statuses.remove(status)
                self._sync_derived_attack(fighter)
                self._mark_listeners_dirty_for_status(context, status)
                self._dispatch_event(
                    context,
                    kind="移除状态后",
                    source=source,
                    target=fighter,
                    values={
                        "状态": status.name,
                        "状态层数": status.stacks,
                        "原因": "来源退场",
                    },
                )
        removed_rules = [
            rule
            for rule in context.battle_rules
            if str(rule.get("来源") or "") == source.id
            and rule.get("来源退场时移除", False)
        ]
        if removed_rules:
            context.battle_rules[:] = [
                rule for rule in context.battle_rules if rule not in removed_rules
            ]
            context.mark_listener_index_dirty()
            for rule in removed_rules:
                self._dispatch_event(
                    context,
                    kind="战场规则变化后",
                    source=source,
                    target=source,
                    values={
                        "规则": str(rule.get("名称") or ""),
                        "方式": "来源退场移除",
                    },
                )

    def _ability_modify_ownership(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        values = self._select_targets(context, source, target, effect.get("目标"))
        if not values:
            return False
        destination = values[0]
        field = str(effect.get("字段") or "阵营")
        if field == "阵营":
            new_side = (
                source.side
                if str(effect.get("阵营") or "己方") == "己方"
                else 1 - source.side
            )
            if destination.side != new_side:
                old_team = (
                    context.left_team if destination.side == 0 else context.right_team
                )
                new_team = context.left_team if new_side == 0 else context.right_team
                old_team.remove(destination)
                new_team.append(destination)
                destination.side = new_side
                context.rebuild_indexes()
        elif field == "主人":
            owners = self._select_targets(
                context, source, target, effect.get("归属目标")
            )
            if not owners:
                return False
            destination.owner_id = owners[0].id
        elif field == "控制者":
            controllers = self._select_targets(
                context, source, target, effect.get("归属目标")
            )
            if not controllers:
                return False
            destination.controller_id = controllers[0].id
        else:
            raise ValueError(f"未知归属字段：{field }")
        return True

    def _ability_replay_effect(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **kwargs,
    ) -> bool:
        scope = str(effect.get("范围") or "上个效果")
        history = [item for item in context.effect_history if item.get("成功")]
        if scope == "自身上个效果":
            history = [item for item in history if item.get("来源") == source.id]
        if not history:
            return False
        item = copy.deepcopy(history[-1])
        destinations = self._select_targets(
            context, source, target, effect.get("目标")
        ) or [target]
        return self._execute_mechanism(
            context,
            source,
            destinations[0],
            item["节点"],
            float(item.get("倍率", 1)) * float(effect.get("倍率", 1)) * multiplier,
            **kwargs,
        )

    def _ability_modify_tactic(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        effect: Mapping[str, Any],
        multiplier: float,
        **_,
    ) -> bool:
        del multiplier
        changed = False
        for fighter in self._select_targets(
            context, source, target, effect.get("目标")
        ):
            mode = str(effect.get("方式") or "替换")
            rules = copy.deepcopy(list(effect.get("战术") or ()))
            fighter.tactic = (
                rules
                if mode == "替换"
                else [*fighter.tactic, *rules] if mode == "追加" else []
            )
            changed = True
        return changed

    def _select_skills(
        self, context: BattleContext, fighter: Fighter, value: object
    ) -> list[str]:
        if not isinstance(value, Mapping):
            return []
        node = self.catalog.parse_node(value)
        if node.executor != "选择技能":
            raise ValueError("技能字段必须使用选择技能")
        return self._skills_select(context, fighter, fighter, value, 0, {}, ())

    def _skills_select(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        selector: Mapping[str, Any],
        *_,
    ) -> list[str]:
        del target
        scope = str(selector.get("范围") or "全部技能")
        candidates = [
            skill
            for skill in source.skills
            if (scope != "冷却中的技能" or source.cooldowns.get(skill.key, 0) > 0)
            and (scope != "可用技能" or self._skill_available(source, skill))
        ]
        if scope == "当前技能":
            candidates = [
                skill for skill in candidates if skill.key == source.current_skill
            ]
        if scope == "指定技能":
            name = str(selector.get("名称") or "")
            candidates = [
                skill for skill in candidates if skill.key == name or skill.name == name
            ]
        order = str(selector.get("排序") or "无")
        if order == "随机":
            candidates = list(candidates)
            context.rng.shuffle(candidates)
        elif order == "冷却从高到低":
            candidates.sort(
                key=lambda skill: source.cooldowns.get(skill.key, 0), reverse=True
            )
        elif order == "冷却从低到高":
            candidates.sort(key=lambda skill: source.cooldowns.get(skill.key, 0))
        elif order == "释放顺序":
            candidates.sort(key=self._skill_order_key)
        count = (
            len(candidates)
            if selector.get("选择全部", False)
            else max(1, int(selector.get("数量", 1)))
        )
        return [skill.key for skill in candidates[:count]]

    def _resolve_value(
        self,
        context: BattleContext | None,
        value: Any,
        source: Fighter | None,
        target: Fighter | None,
        event_amount: float = 0.0,
        event_values: Mapping[str, Any] | None = None,
    ) -> float:
        if type(value) in (int, float):
            return float(value)
        result = self._resolve_any(
            context, value, source, target, event_amount, event_values or {}
        )
        if isinstance(result, bool) or not isinstance(result, (int, float)):
            raise TypeError(f"战斗数值必须是数字：{result !r }")
        return float(result)

    def _resolve_any(
        self,
        context: BattleContext | None,
        value: Any,
        source: Fighter | None,
        target: Fighter | None,
        event_amount: float = 0.0,
        event_values: Mapping[str, Any] | None = None,
    ) -> Any:
        if isinstance(value, Mapping):
            if "能力" not in value:
                return copy_value(dict(value))
                # 与 `_execute_mechanism` / 目标解析两处同一手法：先按对象身份查一次缓存，省掉
                # `parse_node` 的**调用开销**（这一处实测 7,583 次调用里 6,591 次命中）。取值算子里
                # 只有带「能力」的 Mapping 才走解析，`value` 来自装配期冻结的内容、一场里不换。
                # **`context` 可能为 `None`**（没有战斗现场也要算一遍），
                # 所以先判空、没有现场就退回 `parse_node`——语义一字不差；交给处理器的仍是 `dict(value)` 副本。
            node = (
                context.ability_node_cache.get(id(value))
                if context is not None
                else None
            )
            if node is None or node.values is not value:
                node = self.catalog.parse_node(value)
                if context is not None:
                    context.ability_node_cache[id(value)] = node
            handler = self._value_handlers.get(node.executor)
            if handler is None:
                raise ValueError(
                    f"战斗核心未实现数值执行器：{node .executor or '<空>'}"
                )
            return handler(
                context, source, target, value, event_amount, event_values or {}
            )
        return value if value is not None else 0

    def _value_read(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        node: Mapping[str, Any],
        event_amount: float,
        event_values: Mapping[str, Any],
    ) -> Any:
        origin = str(node.get("来源") or "固定值")
        target_value_origins = {
            "目标属性",
            "战斗记录",
            "构筑计量",
            "状态层数",
            "行动条",
            "技能冷却",
        }
        selected = target
        target_dependent = origin in target_value_origins or origin.startswith(
            ("目标当前", "目标已损失")
        )
        if target_dependent or node.get("目标") is not None:
            destinations = self._select_targets(
                context, source, target, node.get("目标")
            ) or [target]
            selected = destinations[0]
        elif context is None or target is None:
            self._select_targets(context, source, target, None)
        if origin == "固定值":
            value: Any = node.get("固定值", 0)
        elif origin == "阵法":
            value = (
                context.formation_values.get(str(node.get("字段") or ""), 0)
                if context is not None
                else 0
            )
        elif origin in {"自身属性", "效果来源属性"}:
            value = source.value(str(node.get("属性") or ""))
        elif origin == "目标属性":
            value = selected.value(str(node.get("属性") or ""))
        elif origin == "事件事实":
            value = event_values.get(str(node.get("事实") or ""), 0)
        elif origin == "本次数值":
            value = event_amount
        elif origin == "保存结果":
            value = context.saved_results.get(str(node.get("名称") or ""), 0)
            field = str(node.get("字段") or "")
            if field and isinstance(value, Mapping):
                value = value.get(field, 0)
        elif origin == "战斗记录":
            values = context.records.get((selected.id, str(node.get("名称") or "")), [])
            value = values[-1] if values else 0
        elif origin == "构筑计量":
            value = context.ability_counters.get(
                (
                    selected.id,
                    self._build_instance(context, node),
                    str(node.get("计量") or ""),
                ),
                0,
            )
        elif origin == "状态层数":
            status_name = str(node.get("状态") or "")
            value = sum(
                status.stacks for status in selected.statuses.named(status_name)
            )
        elif origin == "行动条":
            value = context.action_progress.get(selected.id, 0) * 100
        elif origin == "技能冷却":
            value = sum(
                selected.cooldowns.get(key, 0)
                for key in self._select_skills(context, selected, node.get("技能"))
            )
        elif origin.startswith("目标当前"):
            resource = origin.removeprefix("目标当前")
            value = self._resource_values(selected, resource)[0]
        elif origin.startswith("自身当前"):
            resource = origin.removeprefix("自身当前")
            value = self._resource_values(source, resource)[0]
        elif origin.startswith("目标已损失"):
            current, maximum = self._resource_values(
                selected, origin.removeprefix("目标已损失")
            )
            value = maximum - current
        elif origin.startswith("自身已损失"):
            current, maximum = self._resource_values(
                source, origin.removeprefix("自身已损失")
            )
            value = maximum - current
        else:
            value = event_values.get(origin, 0)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = float(value) * float(node.get("百分比", 100)) / 100.0
            if "最低值" in node:
                value = max(float(node["最低值"]), value)
            if "最高值" in node:
                value = min(float(node["最高值"]), value)
        return value

    def _value_calculate(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        node: Mapping[str, Any],
        amount: float,
        values: Mapping[str, Any],
    ) -> float:
        left = self._resolve_value(
            context, node.get("左值"), source, target, amount, values
        )
        right = self._resolve_value(
            context, node.get("右值"), source, target, amount, values
        )
        mode = str(node.get("方式") or "相加")
        result = {
            "相加": left + right,
            "相减": left - right,
            "相乘": left * right,
            "取小": min(left, right),
            "取大": max(left, right),
        }.get(mode)
        if mode == "相除":
            result = 0.0 if right == 0 else left / right
        elif mode == "取余":
            result = 0.0 if right == 0 else left % right
        elif mode == "乘方":
            result = left**right
        if result is None:
            raise ValueError(f"未知数值计算方式：{mode }")
        result = self._clamp(
            result,
            float(node.get("最低值", -math.inf)),
            float(node.get("最高值", math.inf)),
        )
        return round(result, max(0, int(node.get("保留小数位", 4))))

    def _value_random(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        node: Mapping[str, Any],
        *_,
    ) -> float:
        del source, target
        low, high = float(node.get("最低值", 0)), float(node.get("最高值", 0))
        value = context.rng.uniform(low, high)
        return round(value) if node.get("取整", False) else value

    def _value_aggregate(
        self,
        context: BattleContext,
        source: Fighter,
        target: Fighter,
        node: Mapping[str, Any],
        amount: float,
        values: Mapping[str, Any],
    ) -> float:
        targets = self._select_targets(context, source, target, node.get("目标"))
        mode = str(node.get("方式") or "数量")
        if mode == "数量":
            return float(len(targets))
        data = [
            self._resolve_value(
                context, node.get("数值"), source, fighter, amount, values
            )
            for fighter in targets
        ]
        if not data:
            return 0.0
        return {
            "总和": sum(data),
            "最小": min(data),
            "最大": max(data),
            "平均": sum(data) / len(data),
            "不同值数量": float(len(set(data))),
        }.get(mode, 0.0)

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
            return self._select_targets_uncached(context, source, target, value)
        if context.target_override is not None:
            selector, targets = context.target_override
            if value is selector:
                return list(targets)
        cached = context.target_selector_cache.get(id(value))
        if cached is None or cached[0] is not value:
            if value is None:
                selector = _SCOPE_SELECTORS[DEFAULT_TARGET_SCOPE]
            elif isinstance(value, str):
                scope = value.strip()
                if scope not in TARGET_SCOPES:
                    raise ValueError(
                        "未知目标范围："
                        + (scope or "<空>")
                        + "；可用："
                        + "、".join(TARGET_SCOPES)
                    )
                selector = _SCOPE_SELECTORS[scope]
            elif isinstance(value, Mapping):
                selector = value
            else:
                raise TypeError("目标字段必须是范围名或选择目标对象")
            if self.catalog.parse_node(selector).executor != "选择目标":
                raise ValueError("目标字段必须使用选择目标")
            scope = str(selector.get("范围") or "当前目标")
            simple = (
                scope
                if selector.keys() <= _TARGET_SELECTOR_BARE_KEYS
                and scope in {"自身", "当前目标"}
                else None
            )
            cached = (value, selector, simple)
            context.target_selector_cache[id(value)] = cached
        if self._target_anchor_invalid(context, target, str(cached[1].get("范围") or "当前目标")):
            return []
        if cached[2] is not None:
            chosen = source if cached[2] == "自身" else target
            return self._single_target(context, source, chosen)
        return self._target_select(context, source, target, cached[1])

    def _select_targets_uncached(
        self,
        context: BattleContext | None,
        source: Fighter | None,
        target: Fighter | None,
        value: object,
    ) -> list[Fighter]:
        if value is None:
            selector = _SCOPE_SELECTORS[DEFAULT_TARGET_SCOPE]
        elif isinstance(value, str):
            scope = value.strip()
            if scope not in TARGET_SCOPES:
                raise ValueError(
                    "未知目标范围："
                    + (scope or "<空>")
                    + "；可用："
                    + "、".join(TARGET_SCOPES)
                )
            selector = _SCOPE_SELECTORS[scope]
        elif isinstance(value, Mapping):
            selector = value
        else:
            raise TypeError("目标字段必须是范围名或选择目标对象")
        if self.catalog.parse_node(selector).executor != "选择目标":
            raise ValueError("目标字段必须使用选择目标")
        return self._target_select(context, source, target, selector)

    def _single_target(
        self,
        context: BattleContext | None,
        source: Fighter | None,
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
        if self._target_anchor_invalid(context, target, str(selector.get("范围") or "当前目标")):
            return []
        if selector.keys() <= _TARGET_SELECTOR_BARE_KEYS:
            scope = str(selector.get("范围") or "当前目标")
            if scope in {"自身", "当前目标"}:
                return self._single_target(
                    context, source, source if scope == "自身" else target
                )
        scope = str(selector.get("范围") or "当前目标")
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
        elif scope in {"敌方", "链式"}:
            # 链式不是新执行器：按敌方候选 + 数量/排序选出一列目标，
            # 每个后续目标由伤害/状态的群体衰减处理。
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
            raise ValueError(f"未知目标范围：{scope }")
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
                candidates = [
                    value
                    for value in candidates
                    if self._resource_values(value, resource)[0]
                    < self._resource_values(value, resource)[1]
                ]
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
            if selector.get("选择全部", False)
            else max(1, int(selector.get("数量", 1)))
        )
        return candidates[:count]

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
        raise ValueError(f"未知目标排序：{order }")

        #: 资源 -> `Fighter` 上承载它的属性名。资源身份与字段名的对应关系在这里写一次，
        #: 不再散成 `if 资源 == "血气": return target.health` 这样的三分支（加第四个资源
        #: 就要在每处补一条）。

    _RESOURCE_FIELDS = {
        "血气": "health",
        "精神": "spirit",
        "神魂": "soul",
        "护盾": "shield",
    }

    def _resource_values(self, target: Fighter, resource: str) -> tuple[float, float]:
        """`(当前值, 上限)`。上限取资源声明的 `上限属性`。"""

        definition, field, cap_attribute, _minimum = self._resource_runtime_entry(
            resource
        )
        maximum = (target.shield_max if resource == "护盾"
                   else target.value(cap_attribute, 0.0) if cap_attribute else 0.0)
        return float(getattr(target, field)), max(0.0, float(maximum))

    def _set_resource(self, target: Fighter, resource: str, value: float) -> None:
        _definition, field, _cap_attribute, minimum = self._resource_runtime_entry(
            resource
        )
        setattr(target, field, max(float(minimum), float(value)))

    def _resource_runtime_entry(
        self, resource: str
    ) -> tuple[Mapping[str, Any], str, str, float]:
        entry = self._resource_runtime.get(resource)
        if entry is None:
            self._resource_definition(resource)
            raise AssertionError("unreachable")
        if entry[1] is None:
            raise ValueError(f"战斗核心未登记资源的承载字段：{resource }")
        return entry

    def _resource_field(self, resource: str) -> str:
        field = self._RESOURCE_FIELDS.get(resource)
        if field is None:
            raise ValueError(f"战斗核心未登记资源的承载字段：{resource }")
        return field

    def _current_event(
        self, context: BattleContext, expected: str | None = None
    ) -> EventFrame:
        if not context.event_stack:
            raise ValueError("当前没有可以修改的战斗事件")
        frame = context.event_stack[-1]
        if expected and frame.kind != expected:
            raise ValueError(f"当前事件不是{expected }")
        return frame

    def _event_mutation_allowed(self, frame: EventFrame, field: str) -> bool:
        """这次改写事件在白名单里吗；不在就**拒绝并留痕**（见 `_refuse_event_mutation`）。

        白名单本身是数据（`定义/事件.json` 的 `可修改`），它拦的是「作者写错了挂钩的事件」；
        运行期还会遇到**声明合法、落到别的时点却越界**的情形（保存下来的效果被回放时，
        当前事件与声明时不同）。后者不该把整场战斗炸掉，所以运行期是拒绝 + 事实留痕，
        作者写错则由静态判据当场报出来。
        """

        contract = self.catalog.require_event(frame.kind)
        if field in set(contract.get("可修改") or ()):
            return True
        self._refuse_event_mutation(frame, f"事件 {frame .kind } 不允许修改{field }")
        return False

    @staticmethod
    def _refuse_event_mutation(frame: EventFrame, reason: str) -> None:
        """把「这次改写被拒」记进事件事实，战报与事后审都看得到。"""

        frame.facts["改写非法"] = reason

    def _judgement(
        self,
        context: BattleContext,
        kind: str,
        chance: float,
        roll: float | None = None,
        who: Fighter | None = None,
    ) -> bool:
        source = (
            context.judgement_overrides.get(kind)
            or context.judgement_overrides.get("任意")
            or []
        )
        overrides = list(source)
        if who is not None:
            # `限定` 非空 = 只改这些人的判定；无目标覆盖默认只作用于施术者，
            # 战场环境则显式标记为全局。
            overrides = [
                item
                for item in overrides
                if (not item.get("限定") or who.id in item["限定"])
                and (
                    item.get("限定")
                    or item.get("全局")
                    or not item.get("来源")
                    or item["来源"] == who.id
                )
            ]
        if overrides:
            value = overrides[0]
            mode = value["方式"]
            value["次数"] -= 1
            if value["次数"] <= 0:
                # 必须从原始队列移除。此前的 `pop` 只摘了 who 过滤后的临时列表，
                # 零次覆盖会永久留在 context 里，下一击继续“必定失败”。
                source.remove(value)
            if mode == "必定成功":
                return True
            if mode == "必定失败":
                return False
            if mode == "反转":
                actual = context.rng.random() if roll is None else roll
                return not (actual < self._clamp(chance, 0, 1))
            if mode == "重掷取优":
                actual = context.rng.random() if roll is None else roll
                return min(actual, context.rng.random()) < self._clamp(chance, 0, 1)
        actual = context.rng.random() if roll is None else roll
        return actual < self._clamp(chance, 0, 1)

    @staticmethod
    def _skill_by_key(fighter: Fighter, key: str) -> Skill | None:
        return next((skill for skill in fighter.skills if skill.key == key), None)

    @staticmethod
    def _skill_available(fighter: Fighter, skill: Skill) -> bool:
        return (
            not skill.disabled
            and (not skill.use_limit or skill.uses < skill.use_limit)
            and fighter.cooldowns.get(skill.key, 0) <= 0
        )

    def _skill_order_key(self, skill: Skill) -> tuple:
        values = {
            "释放顺序": int(skill.release_order),
            "来源层级升序": self._source_layer(skill.source_category),
            "装配位序": int(skill.born_order),
            "物品编号": str(skill.source_id),
            "能力序号": int(skill.ability_order),
        }
        order = self.catalog.timing["主动技能"]["排序"]
        return tuple(values[field] for field in order) + (str(skill.key),)

    @staticmethod
    def _skill_from_definition(
        owner: Fighter, index: int, definition: Mapping[str, Any], prefix: str = ""
    ) -> Skill:
        value = dict(definition)
        source_id = str(value.get("编号") or prefix or owner.id)
        return Skill(
            key=str(value.get("编号") or f"{prefix or owner .id }:技能:{index }"),
            name=str(value.get("名称") or f"技能{index +1 }"),
            born_order=index,
            release_order=int(value.get("释放顺序", index + 1)),
            source_id=source_id,
            build_instance=str(value.get("实例") or prefix or ""),
            ability_order=index,
            multiplier=float(value.get("威力倍率", 1)),
            spirit_cost=max(0.0, float(value.get("精神消耗", 0))),
            per_target_spirit_cost=max(
                0.0, float(value.get("每目标精神消耗", 0))
            ),
            group_target_count=max(1, int(value.get("群体目标数", 1))),
            cooldown_actions=max(0, int(value.get("冷却行动", 0))),
            response_id=max(0, int(value.get("响应ID", 0) or 0)),
            extreme=str(value.get("极") or "普通") == "极",
            effects=tuple(copy.deepcopy(value.get("效果") or ())),
            tags=tuple(str(item) for item in value.get("标签") or ()),
            costs=tuple(copy.deepcopy(value.get("额外代价") or ())),
            polling=bool(value.get("轮询", True)),
        )

    @staticmethod
    def _clamp(value: float, minimum: float, maximum: float) -> float:
        return min(float(maximum), max(float(minimum), float(value)))
