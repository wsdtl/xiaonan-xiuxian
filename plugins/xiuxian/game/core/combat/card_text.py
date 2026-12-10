"""把构筑的能力树渲染成玩家读的规则正文。

`说明` 里从「主动」开始的正文由本模块生成，卡头那行风味简介仍由人写。
渲染规则见 `文档/规范/卡面文本规范.md`；本模块是那份规范的唯一实现。

三条硬要求：

* **不猜**。只写引擎已经能表达的东西。节点里没有的语义一律不补。
* **不漏**。任何一个原子能力、任何一个事件都必须有措辞；认不出来就记进
  `unknown` 并在正文里留下 `〈未支持：X〉`，交给调用方与内容验收处理。
* **不改数据**。渲染是只读的，拿同一棵树渲染两次必须完全一样。
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
import json
import re

from ..plain import plain
from .card_display import (
    ActionGaugeEffect,
    AddStatusEffect,
    AtomicChange,
    CardSection,
    DamageEffect,
    DisplayTarget,
    DisplayValue,
    EffectDisplay,
    EffectHeading,
    EffectSequence,
    FormEffect,
    InlineEffectGroup,
    ListenerCondition,
    ListenerDisplay,
    NumericCondition,
    PassiveSkillDisplay,
    PayCostEffect,
    ProbabilityCondition,
    ResourceEffect,
    SkillDisplay,
    SkillSelection,
    StandingAbilityDisplay,
    StatusAttributeChange,
    StatusCondition,
    StatusSelection,
    SurvivalEffect,
    TargetSelection,
    TriggerSkillEffect,
    ValueAggregate,
    ValueCalculation,
    ValueRandom,
    ValueRead,
    _effect_text,
    _join,
    _shortfall_text,
    _without_self_prefix,
)
from .display_text import event_phrase, is_base_attribute, tag_phrase
from .events import (
    BATTLE_START,
    BATTLEFIELD_FORMED,
    ACTION_START,
    ACTION_END,
    ACTION_DECISION_BEFORE,
    DEATH_AFTER,
    KILL_AFTER,
    FORMATION_ROTATED,
    DAMAGE_BEFORE,
    DAMAGE_AFTER,
    RECOVER_BEFORE,
    RECOVER_AFTER,
    STATUS_REMOVED,
)
from .fixed_rules import FixedDamageRule
from .foundation import DEFAULT_TARGET_SCOPE
from .capabilities import (
    is_active_node_type,
    is_reactive_node_type,
    split_node_type,
)
from .targeting import TARGET_SCOPES

#: 取目标时的范围说法。
RANGE_PHRASES = {"任意": "任意角色"}

#: 可以数人头的范围；只有这些范围才写「一名 / N名」。
COUNTABLE = frozenset({
    "己方", "其他己方", "友方单位", "本编组", "敌方", "链式",
    "全体", "任意", "关联对象", "本编组主战者",
})

#: 行动限制的玩家说法；引擎按这些键拦行动（见战斗核心的 _action_restricted）。
ACTION_LIMIT_PHRASES = {
    "行动": "行动",
    "技能": "使用技能",
    "普通攻击": "普通攻击",
    "使用丹药": "使用丹药",
}

SORT_PHRASES = {
    "默认": "",
    "参战位序": "参战位序",
    "随机": "随机",
    "血气比例从低到高": "血气比例最低",
    "神魂比例从低到高": "神魂比例最低",
    "精神比例从低到高": "精神比例最低",
    "护盾比例从低到高": "护盾比例最低",
    "有效气血比例从低到高": "血气与护盾之和占血气上限的比例最低",
    "血气比例从高到低": "血气比例最高",
    "速度从高到低": "速度最高",
    "行动条从高到低": "行动条最前",
    "负面层数从多到少": "负面状态总层数最多",
}

#: 技能与处理段的序号。现有说明用圈码，渲染沿用。
ORDINALS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"


def _ordinal(index: int) -> str:
    return ORDINALS[index - 1] if 1 <= index <= len(ORDINALS) else f"{index }"


def _format_number(value: object) -> str:
    """数值转文本：整数不写小数点，其他保留原始写法。"""

    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _percent(value: object) -> str:
    return f"{_format_number (value )}%"


def _percentage_bonus_text(attribute: object, value: object) -> str:
    amount = float(value or 0)
    direction = "降低" if amount < 0 else "提升"
    return f"{direction}{_percent(abs(amount))}{attribute}"


def _fingerprint(value: object) -> str:
    """比较两段能力树是否一模一样，用来识别「成败分支同内容」这种写法。"""

    return json.dumps(plain(value), ensureplayer_text_punctuation=False, sort_keys=True)


def _is_nodes(value: object) -> bool:
    """判断一个字段是能力节点还是普通值。"""

    return isinstance(value, Mapping) and isinstance(value.get("能力"), str)


def _countable_iteration(node: Mapping) -> bool:
    """`遍历目标` 的范围是不是可数的——只有可数才配「第N名」。"""

    target = node.get("目标")
    if not _is_nodes(target) or str(target.get("能力") or "") != "选择目标":
        return False
    return str(target.get("范围") or "") in COUNTABLE or bool(target.get("选择全部"))


def _accumulated_meters(node: Mapping) -> frozenset[str]:
    """`遍历目标` 的直接效果里由「累加」驱动的计量名。

    只看直接子项（`顺序执行` 摊开一层）：`累加` 藏在条件分支里时，它数的未必是遍历
    名次，译成「第N名」就是猜（`玩家语言映射.md` C1' 的边界条款）。
    """

    if not _countable_iteration(node):
        return frozenset()
    names: set[str] = set()
    pending = list(node.get("效果") or ())
    while pending:
        child = pending.pop(0)
        if not isinstance(child, Mapping):
            continue
        ability = str(child.get("能力") or "")
        if ability == "顺序执行":
            pending[:0] = list(child.get("效果") or ())
            continue
        if ability == "记录战斗事实" and str(child.get("方式") or "") == "累加":
            names.add(str(child.get("名称") or ""))
        elif ability == "修改构筑计量" and str(child.get("方式") or "") == "增加":
            names.add(str(child.get("计量") or ""))
    return frozenset(name for name in names if name)

    #: 能力名（`定义/原子能力.json` 的数据键）→ 渲染方法名。
    #:
    #: **数据键是中文，方法名是英文**：数据层一律中文键，代码标识符一律英文（不是所有机器
    #: 都吃得下中文标识符，而且中文变量名在 diff 里也难对齐）。所以 `_effect` 不拼方法名，
    #: 查这张表。新增原子能力时必须同步对应渲染方法，不能只登记数据键。


ABILITY_RENDERERS: dict[str, str] = {
    "读取数值": "_ability_read_value",
    "计算数值": "_ability_compute_value",
    "随机数值": "_ability_random_value",
    "聚合数值": "_ability_aggregate_value",
    "造成伤害": "_ability_deal_damage",
    "双资源伤害": "_ability_double_damage_text",
    "恢复资源": "_ability_restore_resource",
    "消耗资源": "_ability_spend_resource",
    "设置资源": "_ability_set_resource",
    "转移资源": "_ability_transfer_resource",
    "添加状态": "_ability_add_status",
    "移除状态": "_ability_remove_status",
    "修改状态层数": "_ability_change_status_stacks",
    "修改状态持续": "_ability_change_status_duration",
    "复制状态": "_ability_copy_status",
    "转移状态": "_ability_transfer_status",
    "修改行动条": "_ability_change_action_gauge",
    "修改技能冷却": "_ability_change_skill_cooldown",
    "修改构筑计量": "_ability_change_build_meter",
    "追加攻击": "_ability_extra_attack",
    "转移伤害": "_ability_transfer_damage",
    "属性溢出转化": "_ability_overflow_convert",
    "属性转化": "_ability_attribute_convert",
    "固定增伤": "_ability_fixed_damage",
    "固定破盾": "_ability_fixed_break",
    "百分比加成": "_ability_percentage_bonus",
    "百分比派生": "_ability_derived_percentage",
    "抵挡致命伤害": "_ability_resist_lethal_damage",
    "撤销行动": "_ability_cancel_action",
    "复活": "_ability_revive",
    "修改事件数值": "_ability_modify_event_value",
    "修改事件目标": "_ability_modify_event_target",
    "修改事件标签": "_ability_modify_event_tags",
    "取消事件": "_ability_cancel_event",
    "支付代价": "_ability_pay_cost",
    "触发技能": "_ability_trigger_skill",
    "记录战斗事实": "_ability_record_combat_fact",
    "修改战斗关联": "_ability_modify_battle_relation",
    "修改技能": "_ability_modify_skill",
    "复制技能": "_ability_copy_skill",
    "修改行动意图": "_ability_modify_action_intent",
    "转化事件": "_ability_convert_event",
    "修改判定": "_ability_modify_check",
    "修改战场规则": "_ability_modify_battle_rule",
    "保存结果": "_ability_save_result",
    "切换形态": "_ability_switch_form",
    "修改归属": "_ability_change_owner",
    "回放效果": "_ability_replay_effect",
    "修改战术": "_ability_modify_tactic",
    "固定属性加成": "_ability_fixed_attribute_bonus",
    "顺序执行": "_ability_sequence",
    "条件执行": "_ability_conditional",
    "随机执行": "_ability_random_branch",
    "遍历目标": "_ability_iterate_targets",
    "重复执行": "_ability_repeat",
    "尝试执行": "_ability_attempt",
    "事务执行": "_ability_transaction",
    "监听事件": "_ability_listen_event",
}

#: 条件名（`定义/原子能力.json` 里 `类别 = 条件` 的键）→ 渲染方法名。
CONDITION_RENDERERS: dict[str, str] = {
    "事件事实条件": "_condition_event_fact",
    "概率条件": "_condition_chance",
    "数值条件": "_condition_number",
    "状态条件": "_condition_status",
    "类型条件": "_condition_type",
    "标签条件": "_condition_tags",
    "组合条件": "_condition_group",
}


class CardText:
    """一张卡（或一枚战丹、一条伤势）的规则正文渲染器。"""

    def __init__(self, entity: Mapping[str, object], controls: Mapping | None = None) -> None:
        self.entity = entity
        self.controls = controls or {}
        self.unknown: list[str] = []
        self.statuses: dict[str, Mapping] = {}
        #: 由「遍历目标 + 累加」驱动、只用来数「第几名」的计量名。整卡预扫描，
        #: 因为清零行常写在遍历之外（火莲开头 `[段序]解除`），靠作用域收不到。
        #: 这类计量不上卡面：玩家读「第1名」就够了，`[段序]解除/+1` 是账本。
        self._ranked_meters: frozenset[str] = self._scan_ranked_meters()
        #: 正在展开「状态自带的监听」的层数。只展开一层：状态里再套状态时不再往下走。
        self._status_depth = 0
        self._collect_terms()

        # —— 词条登记 ——————————————————————————————————————————————

    def _collect_terms(self) -> None:
        for node in self._walk(self.entity):
            if node.get("能力") == "添加状态":
                holder = node.get("状态")
                if isinstance(holder, Mapping):
                    name = holder.get("名称") or holder.get("控制类型")
                    if isinstance(name, str):
                        self.statuses.setdefault(name, holder)

    @staticmethod
    def _walk(node: object) -> Iterator[Mapping]:
        if isinstance(node, Mapping):
            yield node
            for value in node.values():
                yield from CardText._walk(value)
        elif isinstance(node, Sequence) and not isinstance(node, (str, bytes)):
            for value in node:
                yield from CardText._walk(value)

    def _flag(self, kind: str, detail: str) -> str:
        """认不出来的东西留痕，交给审查工具报错。"""

        self.unknown.append(f"{kind }:{detail }")
        return f"〈未支持:{detail }〉"

    def _fallback(self, label: str, text_: str) -> str:
        """**解释层兜底**：数据里没写、渲染器自己补了一个说法。

        渲染契约：描述必须与设计一模一样，**不许在解释层兜底**。
        所以这里照旧渲染出一个能读的句子（卡面不至于开天窗），但**必须留痕**——
        调用方可通过 `unknown` 识别兜底；留痕本身不等于已有自动判据覆盖。
        真正该做的是回数据里把那一段补上，而不是让渲染器猜。
        """

        self.unknown.append(f"兜底:{label }")
        return text_

        # —— 入口 ——————————————————————————————————————————————

    def display_sections(self) -> dict[str, CardSection]:
        """按能力角色返回规则说明，栏目布局交给调用方。"""

        abilities = self.entity.get("效果")
        if not isinstance(abilities, Sequence) or isinstance(abilities, (str, bytes)):
            return {}
        actives = [
            item for item in abilities if is_active_node_type(item.get("类型"))
        ]
        passives = [
            item for item in abilities if is_reactive_node_type(item.get("类型"))
        ]
        statics = [item for item in abilities if item.get("能力") == "固定属性加成"]
        # 装配期根能力（不是效果、不进监听），单独成行。
        converts = [
            item
            for item in abilities
            if item.get("能力") in ("属性溢出转化", "属性转化")
        ]
        fixed_damage = [item for item in abilities if item.get("能力") == "固定增伤"]
        fixed_break = [item for item in abilities if item.get("能力") == "固定破盾"]
        percentages = [item for item in abilities if item.get("能力") == "百分比加成"]
        priorities = [item for item in abilities if item.get("能力") == "固定目标优先"]
        others = [
            item
            for item in abilities
            if not item.get("类型")
            and item.get("能力")
            not in (
                "固定属性加成",
                "属性溢出转化",
                "属性转化",
                "固定增伤",
                "固定破盾",
                "百分比加成",
                "固定目标优先",
            )
        ]
        for item in others:
            self._flag("构筑根能力", str(item.get("能力")))

        sections: dict[str, CardSection] = {}
        # 主动、应对、应式是三种并列的栏目，各按节点类型轴收口，不再有「被动/触发」统称。
        # 主动与应对是同一条技能的两个效果，序号接着排：①主动、②应对。
        # 各栏都从 ① 起会让「②应对」永远是 ①，读不出它跟主动是一套的。
        next_ordinal = 1
        if actives:
            rows = []
            for skill in actives:
                rows.append(self._skill_display(next_ordinal, skill))
                next_ordinal += 1
            sections["主动"] = tuple(rows)
        if passives:
            visible = [(skill, self._passive_listeners(skill)) for skill in passives]
            visible = [(skill, listeners) for skill, listeners in visible if listeners]
            if visible:
                # 真意是应式（插链尾），功法的应对是应对（另开根链）。
                # 类型字段（应对/应式/极应对/极应式）直接携带类型轴与极轴，
                # 应对与应式入链方式不同，拆成两个栏目，栏目名就是类型轴本名。
                by_axis: dict[str, list[PassiveSkillDisplay]] = {}
                for skill, listeners in visible:
                    axis, extreme = split_node_type(skill.get("类型"))
                    # 应对（功法）独立带代价，应式（真意）纯应式不带。
                    reactive_energy = None
                    reactive_cooldown = None
                    if axis == "应对":
                        if "精神消耗" in skill:
                            reactive_energy = float(skill.get("精神消耗", 0))
                        if "冷却行动" in skill:
                            reactive_cooldown = int(skill.get("冷却行动", 0))
                    by_axis.setdefault(axis, []).append(PassiveSkillDisplay(
                        _ordinal(next_ordinal),
                        str(skill.get("名称") or ""),
                        listeners,
                        axis,
                        extreme == "极",
                        energy=reactive_energy,
                        cooldown=reactive_cooldown,
                    ))
                    next_ordinal += 1
                # 栏目顺序固定「应对」在前「应式」在后，与类型轴一致；两栏都可能只有其一。
                for axis in ("应对", "应式"):
                    if axis in by_axis:
                        sections[axis] = tuple(by_axis[axis])
        # 常驻是这张卡的第三个效果，序号接着主动和应对往下排。
        standing_base = next_ordinal
        next_ordinal += 1
        standing = [
            StandingAbilityDisplay(
                item["能力"], item, _ordinal(standing_base),
                FixedDamageRule.from_definition(item) if item["能力"] == "固定增伤" else None,
            )
            for item in (*converts, *fixed_damage, *fixed_break, *percentages, *priorities)
        ]
        attribute_groups = (
            tuple((item,) for item in statics) if actives or passives else (statics,)
        )
        for group in attribute_groups:
            rows = tuple(
                (str(key), float(number), not is_base_attribute(key))
                for item in group
                for key, number in self._standing_attributes(item).items()
            )
            if rows:
                standing.append(StandingAbilityDisplay("固定属性加成", {
                    "条目": rows, "缩进": bool(actives or passives),
                }, _ordinal(standing_base + len(standing))))
        if standing:
            sections["常驻"] = tuple(standing)
        return sections

    def _standing_attributes(self, item: Mapping) -> Mapping:
        attributes = item.get("属性")
        if not isinstance(attributes, Mapping):
            self._flag("固定属性加成", "缺少属性")
            return {}
        return attributes

    def _skill_display(self, index: int, skill: Mapping) -> SkillDisplay:
        base_cost = float(skill.get("精神消耗", 0))
        per_target = float(skill.get("每目标精神消耗", 0) or 0)
        count = int(skill.get("群体目标数", 0) or 0)
        grouped = "精神消耗" in skill and per_target > 0 and count > 0
        return SkillDisplay(
            ordinal=_ordinal(index),
            # 技能名已结构性删除（技能名就是功法名），`name` 字段不再有值；
            # 卡面不显示技能名，这里直接留空，不再读「名称」触发「能力缺名称」兜底。
            name="",
            energy=(base_cost + per_target * count if grouped else base_cost)
            if "精神消耗" in skill else None,
            base_energy=base_cost,
            per_target_energy=per_target,
            target_count=count if grouped else 0,
            cooldown=skill.get("冷却行动"),
            maximum_uses=skill.get("使用次数"),
            costs=tuple(self._effect_display(cost) for cost in skill.get("额外代价") or ()),
            effects=tuple(self._require_sequence(skill.get("效果"))),
            sentence=str(skill.get("成句") or "") or self._skill_sentence(skill),
            extreme=split_node_type(skill.get("类型"))[1] == "极",
        )

    def _skill_sentence(self, skill: Mapping) -> str:
        """技能正文能不能整个压成句子。只处理「单个遍历目标」的结构，别的一律返回空。"""

        effects = skill.get("效果")
        if not isinstance(effects, Sequence) or isinstance(effects, (str, bytes)):
            return ""
        sentences: list[str] = []
        plain: list[object] = []
        for item in effects:
            if not isinstance(item, Mapping):
                return ""
            if item.get("能力") == "遍历目标":
                # 遍历要单独成句，先把它之前累积的普通效果冲出去。
                if plain:
                    flushed = self._sentence_effects(plain)
                    if not flushed:
                        return ""
                    sentences.extend(flushed)
                    plain = []
                sentence = self._iterate_sentence(item)
                if not sentence:
                    return ""
                sentences.append(sentence)
                continue
            # 记账/清零是账本，不上卡面。
            if item.get("能力") in ("记录战斗事实", "修改构筑计量"):
                continue
            plain.append(item)
        if plain:
            # 整段一起压，连续相同的 `添加状态` 才能识别成叠层（×2）。
            flushed = self._sentence_effects(plain)
            if not flushed:
                return ""
            sentences.extend(flushed)
        return "。".join(sentences)

    def _passive_listeners(self, skill: Mapping) -> tuple[ListenerDisplay, ...]:
        """把一条被动监听节点转成监听事实。

        重构后「被动技能壳」已废：`skill` 本身就是 `监听事件` 节点（`类型` 轴
        直接写 `应对`/`应式`），不再是「壳节点包着监听事件」的旧结构。
        """

        return (_listener_display(self, skill),)

    def _listener(self, node: Mapping) -> list[str]:
        """一条被动监听。写法见 `文档/规范/说明模版.md`：

        触发条件独立成行；触发上限**单独成行、置于效果之前**（原来挤在「明细」里）；
        效果按「依次执行：」+ `•` 分条。
        """

        return self._listener_lines(_listener_display(self, node))

    def _listener_lines(self, listener: ListenerDisplay) -> list[str]:
        """与卡面共用同一条监听排版，避免两套措辞。"""

        return _card_listener_lines(listener)

    def _trigger_subject(self, node: Mapping) -> tuple[str, str]:
        event = str(node.get("事件") or "")
        phrase = event_phrase(event)
        if phrase is None:
            phrase = self._flag("事件", event)
        return str(node.get("阵营关系") or ""), phrase

    @staticmethod
    def _listener_limits(node: Mapping) -> tuple[tuple[str, int], ...]:
        limits = []
        chain_limit = int(node.get("每条根链最多触发", 1))
        if chain_limit != 1:
            limits.append(("同一连锁", chain_limit))
        same_source_limit = int(node.get("同一事件来源每条根链最多触发", 0) or 0)
        if same_source_limit:
            limits.append(("同一来源同一连锁", same_source_limit))
        for field, kind in (
            ("每场战斗最多触发", "整场"),
            ("每次全场主行动最多触发", "每次行动"),
            ("自身行动间隔最多触发", "每次自身行动"),
        ):
            count = node.get(field)
            if count is not None and (kind != "每回合自身行动" or count):
                limits.append((kind, int(count)))
        return tuple(limits)

    def _strip_card_prefix(self, label: str) -> str:
        """去掉和卡名重复的系列前缀：`炎帝·焚诀` 这张卡上的 `炎帝·焚诀蓄势` → `焚诀蓄势`。

        卡面整页都在讲同一个人的功法，前缀每行重复一遍只是噪音。
        """
        head = str(self.entity.get("名称") or "").split("·", 1)[0]
        if head and label.startswith(head + "·"):
            return label[len(head) + 1:]
        return label

    @staticmethod
    def _counter_display(name: object) -> str:
        """计量在正文里的名字；兵势档只留「兵势」，不把内部键写进卡面。"""
        text = str(name or "")
        if text.startswith("兵势档"):
            return "兵势"
        return text

    def _effects(self, nodes: object) -> str:
        """效果数组按 `；然后` 连接——数组顺序就是结算顺序。"""

        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return self._flag("效果", "不是数组")
        parts = [self._effect(node) for node in nodes]
        return ";然后".join(part for part in parts if part)

    def _block(self, nodes: object, *, separator: str = ";然后") -> str:
        """嵌套效果块用圆括号包起来。

        顶层步骤之间已经是 `；然后`，嵌套块如果也用 `；` 就会读不出层级，
        玩家分不清哪一步在条件里面。
        """

        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return self._flag("效果块", "不是数组")
        parts = []
        for node in nodes:
            text = self._effect(node)
            # 「对至多N名敌方」已经说了上限，括号里的「最多N个目标」是同一条信息第二次。
            # 这条路径（重复/条件/事务里的伤害）不走 `_sentence_damage`，得在这里补一遍。
            if isinstance(node, Mapping) and int(node.get("最多目标", 0) or 0):
                text = self._drop_target_cap_text(text)
            parts.append(text)
        body = separator.join(part for part in parts if part)
        return f"({body })" if len(parts) > 1 else body

        # —— 分段层：按 `文档/规范/说明模版.md` 把效果排成「整句 + • 分条」 ————————————

        #: 需要单独成段（而不是挤进一行）的组合能力。

    _BLOCK_ABILITIES = frozenset(
        {"随机执行", "事务执行", "遍历目标", "遍历", "条件执行", "尝试执行"}
    )

    def _require_sequence(
        self, nodes: object, *, prefix: str = ""
    ) -> list[EffectDisplay]:
        """把一串效果排成多行：组合能力各成一段，连续同类动作合成一条。

        `文档/规范/说明模版.md` 的书写约定：每个独立结算动作用 `•` 单独一条；同一触发时机、
        同一目标的连续计量增加可合并（`[裂岳锋痕]+23`）。不这么做就会读成
        一行十几个「；然后」，正是原来的问题。
        """

        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return [self._flag("效果", "不是数组")]
        lines: list[EffectDisplay] = []
        # 同一技能里连着两条效果指向同一个对象时，第二条起写「对其」，
        # 不再重复「对一名敌方」——那会让玩家以为是各选一次。
        previous_target: object = None
        index = 0
        while index < len(nodes):
            node = nodes[index]
            index += 1
            if not isinstance(node, Mapping):
                lines.append("•" + self._flag("效果", str(node)) + ";")
                continue
            ability = str(node.get("能力") or "")
            if ability == "随机执行":
                lines.extend(self._random_section(node, prefix=prefix))
                # 模版：随机块之后若还有同级效果，**另起一段**写明「随机效果结算后」，
                # 而不是把它塞成随机块里的一条 `•`。
                trailing = nodes[index:]
                if trailing:
                    lines.append(EffectHeading("随机之后", prefix))
                    for item in trailing:
                        if isinstance(item, Mapping):
                            lines.append(self._effect_line(item))
                        else:
                            lines.append("•" + self._flag("效果", str(item)) + ";")
                    break
                continue
            if ability == "顺序执行":
                lines.extend(self._require_sequence(node.get("效果"), prefix=prefix))
            elif ability in self._BLOCK_ABILITIES:
                lines.extend(self._block_section(node, prefix=prefix))
            elif self._has_block_inside(node):
                # 本身是叶子，但体内（条件/尝试/随机）还有组合段或多个动作：先摊引导句，
                # 再让内层自己展开，不能在外面盖一个 `•` 把它压回一行。
                lines.append(self._effect(node).rstrip(".;") + ",则:")
                lines.extend(
                    self._require_sequence(self._inner_nodes(node), prefix=prefix)
                )
            else:
                raw = _effect_text(self._effect_display(node, bullet_prefix=prefix))
                text = raw
                # 可叠层状态一律标层数，1 层也标：旁边有 ×2 时，不标的那个看着像漏了。
                # 层数直接读 `状态.层数`，不再靠「重复 N 条」折叠。
                if node.get("能力") == "添加状态" and _is_stackable(node):
                    holder = node.get("状态") if isinstance(node.get("状态"), Mapping) else {}
                    text = _attach_repeat(text, max(1, int(holder.get("层数") or 1)))
                # 跟上一条效果打的是同一个对象，把「对一名敌方」收成「对其」。
                # 「自身」不参与：自身 = 施法者，不是「前面那个对象」，缩写成「并对其」
                # 会让玩家以为状态加给了上一个敌人。
                if (previous_target is not None and node.get("目标") == previous_target
                        and not _is_self_target(node.get("目标"))):
                    text = re.sub(r"^对[^,造成的]{1,12}(?=造成|施加|恢复|消耗|移除)", "并对其", text, count=1)
                lines.append(text)
                if node.get("目标") is not None and not _is_self_target(node.get("目标")):
                    previous_target = node.get("目标")
        return lines

        #: 装着「一串动作」的字段名——`_inner_nodes` 只看这些，避免把目标/状态定义也
        #: 当成独立步骤（那样 `选择目标` 会被单独渲染成一条，实测炸出 4781 处未支持）。

    _ACTION_KEYS = (
        "效果",
        "尝试效果",
        "成功效果",
        "失败效果",
        "成立效果",
        "不成立效果",
        "条件效果",
    )

    def _inner_nodes(self, node: Mapping) -> list:
        """叶子体内还嵌着的动作（用于把它摊成引导句 + 分条）。

        只看 `_ACTION_KEYS` 里那几种「一串动作」的字段；`顺序执行` 继续拆开成它的子项，
        否则「尝试效果=顺序执行[4 步]」会被当成一整块，判定不出「体内需要分条」，
        那 4 步就又被压回一行。
        """

        out: list = []

        def visit(value: object) -> None:
            if isinstance(value, Mapping):
                if str(value.get("能力")) == "顺序执行":
                    inner = value.get("效果")
                    if isinstance(inner, Sequence) and not isinstance(
                        inner, (str, bytes)
                    ):
                        for child in inner:
                            visit(child)
                        return
                if isinstance(value.get("能力"), str):
                    out.append(value)
                    return
                for child in value.values():
                    visit(child)
            elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
                for child in value:
                    visit(child)

        for key in self._ACTION_KEYS:
            visit(node.get(key))
        return [item for item in out if item is not node]

    def _has_block_inside(self, node: Mapping) -> bool:
        """这个叶子体内是否该摊成引导句 + 分条。

        体内有组合段（条件/尝试/随机/遍历）**或**有多个动作时都算——多个动作摊成
        `•` 条目正是模版的要求。
        """

        inner = self._inner_nodes(node)
        if len(inner) > 1:
            return True
        for child in inner:
            if (
                isinstance(child, Mapping)
                and str(child.get("能力") or "") in self._BLOCK_ABILITIES
            ):
                return True
        return False

    def _random_section(self, node: Mapping, *, prefix: str = "") -> list[EffectDisplay]:
        """`随机执行` 自成一段：引导句 + `•` 逐项。"""

        options = node.get("选项") or []
        lines: list[EffectDisplay] = [
            EffectHeading(
                "随机开始", prefix, str(len(options)), _format_number(node.get("抽取数量")),
                node.get("是否放回") is False,
            )
        ]
        for option in options:
            lines.append(self._effect_line(option))
        return lines

    def _block_section(self, node: Mapping, *, prefix: str = "") -> list[EffectDisplay]:
        """一个组合能力自成一段：引导句 + `•` 分条。"""

        ability = str(node.get("能力") or "")
        if ability == "随机执行":
            return self._random_section(node, prefix=prefix)
        if ability == "事务执行":
            return self._transaction(node, prefix=prefix)
        if ability in ("遍历目标", "遍历"):
            target = self._display_target(node.get("目标"))
            lines: list[EffectDisplay] = [EffectHeading("遍历开始", prefix, target=target)]
            inner = node.get("效果")
            if isinstance(inner, Sequence) and not isinstance(inner, (str, bytes)):
                with self._rank_scope(node):
                    for item in inner:
                        lines.append(self._effect_line(item))
            return lines
        if ability == "条件执行":
            # 「若〈判据〉则：」+ 成立效果分条；不成立再起一句。
            # 分支里的项**继续走 `_sequence`**，嵌套的组合段才会各自展开，不会被压平。
            raw = node.get("条件")
            if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)) and raw:
                conditions = tuple(self._listener_condition(condition) for condition in raw)
                has_judge = len(conditions) > 1 or any(conditions)
                fallback = "" if has_judge else self._fallback("条件执行缺条件", "若成立")
                heading = EffectHeading("条件开始", prefix, fallback, conditions=conditions if has_judge else ())
            else:
                judge = self._conditions(raw) if raw else ""
                heading = EffectHeading(
                    "条件开始", prefix, f"若{judge}" if judge else self._fallback("条件执行缺条件", "若成立"),
                )
            lines: list[EffectDisplay] = [heading]
            lines.extend(
                self._require_sequence(
                    self._branch(node.get("成立效果")), prefix=prefix
                )
            )
            fallback = self._branch(node.get("不成立效果"))
            if fallback:
                lines.append(EffectHeading("条件否则", prefix))
                lines.extend(self._require_sequence(fallback, prefix=prefix))
            return lines
        if ability == "尝试执行":
            lines = [EffectHeading("尝试开始", prefix)]
            lines.extend(
                self._require_sequence(
                    self._branch(node.get("尝试效果")), prefix=prefix
                )
            )
            success = node.get("成功效果")
            failure = node.get("失败效果")
            if failure is not None and _fingerprint(success) == _fingerprint(failure):
                # 引擎里唯一能表达「无论如何都做某件事」的写法，文本上收成一句。
                lines.append(EffectHeading("无论成败", prefix))
                lines.extend(
                    self._require_sequence(self._branch(success), prefix=prefix)
                )
                return lines
            ok = self._branch(success)
            if ok:
                lines.append(EffectHeading("尝试成功", prefix))
                lines.extend(self._require_sequence(ok, prefix=prefix))
            bad = self._branch(failure)
            if bad:
                lines.append(EffectHeading("尝试失败", prefix))
                lines.extend(self._require_sequence(bad, prefix=prefix))
            return lines
        return [self._effect_line(node, prefix)]

    @staticmethod
    def _branch(nodes: object) -> list:
        """分支效果统一取成列表（`顺序执行` 拆开，其余原样）。"""

        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return []
        if (
            len(nodes) == 1
            and isinstance(nodes[0], Mapping)
            and str(nodes[0].get("能力") or "") == "顺序执行"
        ):
            inner = nodes[0].get("效果")
            if isinstance(inner, Sequence) and not isinstance(inner, (str, bytes)):
                return list(inner)
        return list(nodes)

    def _transaction(self, node: Mapping, *, prefix: str = "") -> list[EffectDisplay]:
        """`事务执行`：一条「连续执行」段，失败时整段回滚。"""

        name = str(node.get("名称") or "").strip()
        lines: list[EffectDisplay] = [EffectHeading("事务开始", prefix, name)]
        for item in node.get("效果") or ():
            lines.append(self._effect_line(item))
        failure = node.get("失败效果")
        if failure:
            lines.append(EffectHeading("事务失败", prefix))
            for item in failure:
                lines.append(self._effect_line(item))
        return lines

    def _effect_display(self, node: object, *, bullet_prefix: str | None = None) -> EffectDisplay:
        if isinstance(node, Mapping):
            if "目标分支" in node:
                return self._target_branch_display(node, bullet_prefix)
            mode = node.get("能力")
            if mode == "修改行动条":
                return self._action_gauge_fields(node, bullet_prefix=bullet_prefix)
            if mode in ("恢复资源", "消耗资源", "设置资源"):
                return self._resource_fields(node, mode, bullet_prefix=bullet_prefix)
            if mode == "添加状态":
                return self._add_status_fields(node, bullet_prefix=bullet_prefix)
            if mode in ("造成伤害", "双资源伤害"):
                return self._damage_fields(
                    node, double=mode == "双资源伤害", bullet_prefix=bullet_prefix,
                )
            if mode == "触发技能":
                return self._trigger_skill_fields(node, bullet_prefix=bullet_prefix)
            if mode == "支付代价":
                return self._pay_cost_fields(node, bullet_prefix=bullet_prefix)
            if mode in (
                "修改构筑计量", "追加攻击", "移除状态", "修改技能冷却", "转移伤害", "取消事件",
                "转移资源", "复制技能", "修改事件数值", "修改事件目标", "修改行动意图",
            ):
                return self._atomic_change(node, mode, bullet_prefix=bullet_prefix)
            if mode == "切换形态":
                return self._form_fields(node, bullet_prefix=bullet_prefix)
            if mode in ("抵挡致命伤害", "复活", "撤销行动"):
                return self._survival_fields(node, mode, bullet_prefix=bullet_prefix)
            if mode == "顺序执行":
                nodes = node.get("效果")
                if isinstance(nodes, Sequence) and not isinstance(nodes, (str, bytes)):
                    steps = tuple(
                        step for child in nodes if (step := self._effect_display(child))
                    )
                    if steps:
                        return EffectSequence(steps, bullet_prefix)
            if mode in self._BLOCK_ABILITIES or mode == "重复执行":
                return self._inline_group(node, str(mode), bullet_prefix=bullet_prefix)
        text = self._effect(node)
        # 空前缀不加项目符号：`_require_sequence` 的 prefix 默认是空串，
        # 用 `is None` 判断会让每个单步骤都凭空多出 `•` 和 `;`。
        return text if not bullet_prefix else f"•{bullet_prefix}{text};"

    def _target_branch_display(self, node: Mapping, bullet_prefix: str | None) -> EffectDisplay:
        branch = node["目标分支"]
        choices = branch["分支"]
        effect = {key: value for key, value in node.items() if key != "目标分支"}
        if len(choices) == 1 and not choices[0].get("条件"):
            return self._effect_display(
                {**effect, "目标": choices[0]["目标"]}, bullet_prefix=bullet_prefix,
            )
        weighted = branch.get("方式") == "权重"
        heading = "从符合条件且有可选目标的项中按权重选一项" if weighted else "按顺序执行第一个符合条件且有可选目标的项"
        alternatives = []
        for choice in choices:
            condition = self._conditions(choice["条件"]) if choice.get("条件") else ""
            text = _effect_text(self._effect_display({**effect, "目标": choice["目标"]}))
            qualifiers = f"若{condition}," if condition else ""
            if weighted:
                weight = max(0.0, float(choice.get("权重") or 1))
                qualifiers += f"权重{_format_number(weight)},"
            alternatives.append(f"{qualifiers}{text}")
        text = f"{heading}:" + " / ".join(alternatives)
        # 空前缀不加项目符号：`_require_sequence` 的 prefix 默认是空串，
        # 用 `is None` 判断会让每个单步骤都凭空多出 `•` 和 `;`。
        return text if not bullet_prefix else f"•{bullet_prefix}{text};"

    def _inline_block(self, nodes: object) -> EffectDisplay:
        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return self._flag("效果块", "不是数组")
        steps = tuple(step for node in nodes if (step := self._effect_display(node)))
        return EffectSequence(steps, None, parenthesized=len(nodes) > 1)

    def _inline_group(
        self, node: Mapping, mode: str, *, bullet_prefix: str | None,
    ) -> InlineEffectGroup:
        match mode:
            case "条件执行":
                raw = node.get("条件")
                conditions = (
                    tuple(self._listener_condition(condition) for condition in raw)
                    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes))
                    else (self._conditions(raw),)
                )
                return InlineEffectGroup(
                    mode, self._inline_block(node.get("成立效果")),
                    self._inline_block(node["不成立效果"]) if node.get("不成立效果") else None,
                    conditions=conditions, bullet_prefix=bullet_prefix,
                )
            case "遍历目标" | "遍历":
                with self._rank_scope(node):
                    block = self._inline_block(node.get("效果"))
                return InlineEffectGroup(
                    "遍历", block,
                    target=self._display_target(node.get("目标")), bullet_prefix=bullet_prefix,
                )
            case "重复执行":
                return InlineEffectGroup(
                    mode, self._inline_block(node.get("效果")),
                    argument=self._display_value(node.get("次数")), flag=bool(node.get("失败时停止")),
                    bullet_prefix=bullet_prefix,
                )
            case "事务执行":
                return InlineEffectGroup(
                    mode, self._inline_block(node.get("效果")),
                    self._inline_block(node["失败效果"]) if node.get("失败效果") else None,
                    bullet_prefix=bullet_prefix,
                )
            case "尝试执行":
                trial = self._inline_block(node.get("尝试效果"))
                success, failure = node.get("成功效果"), node.get("失败效果")
                always = failure is not None and _fingerprint(success) == _fingerprint(failure)
                return InlineEffectGroup(
                    mode, trial, self._inline_block(failure) if failure is not None and not always else None,
                    self._inline_block(success), flag=always, bullet_prefix=bullet_prefix,
                )
            case "随机执行":
                return InlineEffectGroup(
                    mode, "", argument=str(node.get("抽取数量") or 1), flag=bool(node.get("是否放回")),
                    options=tuple(self._effect_display(item) for item in node.get("选项") or ()),
                    bullet_prefix=bullet_prefix,
                )
        raise ValueError(mode)

    def _effect_line(self, node: object, prefix: str = "") -> EffectDisplay:
        return self._effect_display(node, bullet_prefix=prefix)

    def _effect(self, node: object) -> str:
        if not isinstance(node, Mapping):
            return self._flag("效果", str(node))
        if "目标分支" in node:
            return _effect_text(self._effect_display(node))
        ability = str(node.get("能力") or "")
        name = ABILITY_RENDERERS.get(ability)
        handler = getattr(self, name, None) if name else None
        if handler is None:
            return self._flag("原子能力", ability)
        return handler(node)

    def _scan_ranked_meters(self) -> frozenset[str]:
        """整卡找出「遍历里累加、只用于数第几名」的计量名。"""

        found: set[str] = set()

        def walk(node: object) -> None:
            if isinstance(node, Mapping):
                if node.get("能力") == "遍历目标":
                    found.update(_accumulated_meters(node))
                for value in node.values():
                    walk(value)
            elif isinstance(node, (list, tuple)):
                for value in node:
                    walk(value)

        walk(self.entity.get("能力") or ())
        return frozenset(found)

    @contextmanager
    def _rank_scope(self, node: Mapping) -> Iterator[None]:
        """进入 `遍历目标`：这一层由「累加」驱动的计量在正文里读作「第N名」。"""

        names = _accumulated_meters(node)
        saved = self._ranked_meters
        if names:
            self._ranked_meters = saved | names
        try:
            yield
        finally:
            self._ranked_meters = saved

    def _iteration_rank(self, node: Mapping) -> str:
        """条件行是不是「遍历的第几名」。

        `●[炎帝·火莲段序]为1:` 里的名字是内部账本名，卡上没有定义、战报里也看不见
        （`玩家语言映射.md` C1'）；它数的就是「现在打到第几名」，所以直接说第几名。
        """

        left = node.get("左值")
        if not _is_nodes(left) or str(left.get("能力") or "") != "读取数值":
            return ""
        if str(left.get("来源") or "") != "战斗记录":
            return ""
        if str(left.get("名称") or "") not in self._ranked_meters:
            return ""
        if str(node.get("比较") or "") != "等于":
            return ""
        right = node.get("右值")
        if not isinstance(right, (int, float)) or isinstance(right, bool):
            return ""
        return f"第{_format_number(right)}名"

    def _conditions(self, nodes: object) -> str:
        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return self._flag("条件", "不是数组")
        if len(nodes) == 1:
            return self._condition(nodes[0])
        return "且".join(self._condition(node) for node in nodes)

    def _condition(self, node: object) -> str:
        if not isinstance(node, Mapping):
            return self._flag("条件", str(node))
        ability = str(node.get("能力") or "")
        name = CONDITION_RENDERERS.get(ability)
        handler = getattr(self, name, None) if name else None
        if handler is None:
            return self._flag("条件能力", ability)
        return handler(node)

    def _value(self, node: object) -> str:
        """数值位置：能力节点走渲染，裸值直接写。

        序列与映射**不能直接 `str()`**：那会把 `('烙印',)`、`{'行动': …}`、
        `mappingproxy(…)` 这些 **Python 内部表现的 `repr`** 印到卡面上；而且同一个值
        在不同读取路径下包装不同（`MappingProxy` 还是展开深拷贝后的普通字典），正文
        就跟着变。序列按中文顿号连写，映射写成 `[键=值]`。
        """

        if _is_nodes(node):
            return self._effect(node)
        if isinstance(node, (int, float)) and not isinstance(node, bool):
            return _format_number(node)
        if isinstance(node, Mapping):
            return (
                "["
                + ",".join(
                    f"{key }={self ._value (value )}" for key, value in node.items()
                )
                + "]"
            )
        if isinstance(node, (list, tuple)):
            return ",".join(self._value(item) for item in node)
        return str(node)

        # —— 目标 ——————————————————————————————————————————————

    def _target(self, node: object) -> str:
        if node is None:
            # 引擎的缺省：`目标` / `归属` / `接收目标` 省略 = 「当前目标」
            # （`foundation.DEFAULT_TARGET_SCOPE`，一处声明；这里读同一个常量，不另写字面量）。
            return RANGE_PHRASES.get(DEFAULT_TARGET_SCOPE, DEFAULT_TARGET_SCOPE)
        if not _is_nodes(node):
            return self._value(node)
        ability = str(node.get("能力"))
        if ability == "选择目标":
            return self._select_target(node)
        if ability == "选择技能":
            return self._select_skill(node)
        if ability == "选择状态":
            return self._select_status(node)
        return self._effect(node)

    def _display_target(self, node: object) -> DisplayTarget:
        if _is_nodes(node) and node.get("能力") == "选择目标":
            return self._target_fields(node)
        return self._target(node)

    def _target_fields(self, node: Mapping) -> TargetSelection:
        scope = str(node.get("范围") or "")
        if scope in TARGET_SCOPES:
            phrase = RANGE_PHRASES.get(scope, scope)
        else:
            phrase = self._flag("选择目标.范围", scope)
        # 「事件承受者」是引擎取值时机词。「该角色」在上文没有先行词时读者不知道指谁
        # （「每当自身命中后,对该角色施加…」——谁？）。「目标」是卡面通用词，
        # 读者默认就懂：这一下落到的那个对象。
        if scope == "事件承受者":
            phrase = "目标"
        order = node.get("排序") or "默认"
        orders = (order,) if isinstance(order, str) else order
        order_text = [SORT_PHRASES.get(key, key) for key in orders if key != "随机"]
        order_text = [label for label in order_text if label]
        if "随机" in orders:
            order_text.append("并列时随机" if order_text else "随机")
        count = node.get("数量")
        select_all = bool(node.get("选择全部"))
        countable = scope in COUNTABLE and not select_all
        single = countable and (count is None or float(count) == 1)
        life = node.get("生存状态")
        return TargetSelection(
            scope=phrase,
            single=single,
            count=_format_number(count) if countable and not single else "",
            all_members=select_all and scope in COUNTABLE and scope != "全体",
            limit=_format_number(count) if select_all and count is not None else "",
            life=str(life) if life not in (None, "任意") else "",
            exclude_self=bool(node.get("排除自身")),
            identity=str(node.get("身份") or ""),
            status=str(node.get("拥有状态") or ""),
            relation=str(node.get("关联") or ""),
            order=",其次".join(order_text),
        )

    def _select_target(self, node: Mapping) -> str:
        return str(self._target_fields(node))

    def _skill_selection(self, node: object) -> str | SkillSelection:
        if not isinstance(node, Mapping):
            return self._flag("技能字段不是选择技能", str(node))
        scope = str(node.get("范围") or "全部技能")
        if scope not in ("全部技能", "可用技能", "冷却中的技能", "当前技能", "指定技能"):
            scope = self._flag("选择技能.范围", scope)
        order = str(node.get("排序") or "无")
        all_members = bool(node.get("选择全部"))
        if all_members or order not in ("随机", "冷却从低到高", "冷却从高到低", "释放顺序"):
            order = ""
        count = node.get("数量")
        return SkillSelection(
            scope,
            str(node.get("名称")) if scope == "指定技能" else "",
            order,
            _format_number(count) if count is not None and not all_members and not order else "",
            all_members,
        )

    def _select_skill(self, node: object) -> str:
        return str(self._skill_selection(node))

    def _status_selection(self, node: object) -> str | StatusSelection:
        if not isinstance(node, Mapping):
            return self._flag("状态字段不是选择状态", str(node))
        order = str(node.get("排序") or "")
        count = node.get("数量")
        all_members = bool(node.get("选择全部"))
        return StatusSelection(
            self._display_target(node.get("目标")),
            str(node.get("名称") or ""),
            str(node.get("分类") or ""),
            order if order in ("层数从高到低", "剩余行动从少到多") else "",
            _format_number(count) if count is not None and not all_members else "",
            all_members,
        )

    def _select_status(self, node: object) -> str:
        return str(self._status_selection(node))

        # —— 条件 ——————————————————————————————————————————————

    def _condition_chance_fields(self, node: Mapping) -> ProbabilityCondition:
        return ProbabilityCondition(self._display_value(node.get("概率")))

    def _condition_number_fields(self, node: Mapping) -> NumericCondition | str:
        rank = self._iteration_rank(node)
        if rank:
            return rank
        return NumericCondition(
            self._display_value(node.get("左值")),
            str(node.get("比较") or ""),
            self._display_value(node.get("右值")),
        )

    def _condition_status_fields(self, node: Mapping) -> StatusCondition:
        comparison = str(node.get("比较") or "")
        return StatusCondition(
            self._display_target(node.get("目标")),
            str(node.get("状态")),
            comparison,
            _format_number(node.get("层数")) if comparison else "",
        )

    def _condition_chance(self, node: Mapping) -> str:
        return self._condition_chance_fields(node).text()

    def _condition_number(self, node: Mapping) -> str:
        fields = self._condition_number_fields(node)
        return fields if isinstance(fields, str) else fields.text()

    def _condition_status(self, node: Mapping) -> str:
        return self._condition_status_fields(node).text()

    def _listener_condition(self, node: object) -> ListenerCondition:
        if isinstance(node, Mapping):
            match node.get("能力"):
                case "概率条件":
                    return self._condition_chance_fields(node)
                case "数值条件":
                    return self._condition_number_fields(node)
                case "状态条件":
                    return self._condition_status_fields(node)
        return self._condition(node)

    def _condition_event_fact(self, node: Mapping) -> str:
        # 「事实」是引擎字段名（行动类型 / 状态类别 / 资源 / 伤害形式），
        # 直接拼成「行动类型等于技能」玩家读不懂；按字段换成一句话。
        fact = str(node.get("事实") or "")
        value = self._value(node.get("值"))
        relation = str(node.get("比较") or "等于")
        if relation == "等于":
            if fact == "状态类别":
                return f"本次状态属{value}"
            if fact == "资源":
                # 玩家读的是「自身受到伤害后，挨的是什么伤害」，主语落在伤害上。
                return f"受到的是{value}伤害"
            if fact == "行动类型":
                return f"本次行动是{value}"
            if fact == "伤害形式":
                return f"本次伤害形式是{value}"
        if fact == "状态类别":
            return f"状态类别{relation}{value}"
        return f"{fact}{relation}{value}"

    def _condition_type(self, node: Mapping) -> str:
        # 引擎的缺省：`对象` 省略按「目标」（`mechanics._condition_type`），所以正文照写。
        raw = str(node.get("对象") or "")
        if not raw:
            return f"目标是{node .get ('值')}"
        if raw not in ("来源", "目标"):
            raw = self._fallback("类型条件对象不认识", "目标")
        return f"{raw }是{node .get ('值')}"

    def _condition_tags(self, node: Mapping) -> str:
        relation = {
            "包含任一": "包含任一",
            "包含全部": "包含全部",
            "全部不含": "全部不含",
            "为空": "为空",
            "数量至少": "至少",
        }.get(str(node.get("关系") or ""), str(node.get("关系") or ""))
        labels = node.get("事件标签")
        # 标签是作者给伤害分类的内部词（`炎帝回尺`/`炎帝主莲`），玩家读不懂。
        # 词表里登记过就用整句话替换；没登记的保留方括号原名，不猜它的意思。
        if isinstance(labels, Sequence):
            rendered = _join([tag_phrase(item) or f"[{item}]" for item in labels])
        else:
            rendered = ""
        if relation in ("为空", "数量至少"):
            count = (
                f"{_format_number (node .get ('数量'))}个"
                if relation == "数量至少"
                else ""
            )
            return f"标签{relation }{count }"
        # 「本次事件的标签包含全部:[X]」把字段名念了一遍；玩家只关心带了什么标签。
        if relation == "包含全部":
            return rendered
        if relation == "包含任一":
            return f"{rendered}(任一)"
        return f"标签{relation }:{rendered }"

    def _condition_group(self, node: Mapping) -> str:
        raw = str(node.get("关系") or "")
        relation = {
            "全部成立": "且",
            "任一成立": "或",
            "全部不成立": "且都不成立",
        }.get(raw)
        if relation is None:
            # 引擎的缺省是「全部成立」，其余取值直接抛错——所以缺省照写，写了不认识的要报出来。
            relation = "且" if not raw else self._fallback("组合条件关系不认识", "且")
        return relation.join(self._condition(item) for item in node.get("条件") or ())

        # —— 数值 ——————————————————————————————————————————————

    def _display_value(self, node: object) -> DisplayValue:
        if _is_nodes(node):
            if node["能力"] == "读取数值":
                return self._read_value_fields(node)
            if node["能力"] == "计算数值":
                return self._calculate_fields(node)
            if node["能力"] == "随机数值":
                return ValueRandom(
                    _format_number(node.get("最低值", 0)),
                    _format_number(node.get("最高值", 0)),
                    bool(node.get("取整", False)),
                )
            if node["能力"] == "聚合数值":
                mode = str(node.get("方式") or "数量")
                operand = node.get("数值")
                return ValueAggregate(
                    self._display_target(node.get("目标")), mode,
                    self._display_value(0 if operand is None else operand) if mode != "数量" else None,
                )
        return self._value(node)

    def _read_value_fields(self, node: Mapping) -> ValueRead:
        source = str(node.get("来源") or "")
        owner = self._display_target(node.get("目标"))
        kind = source
        reference = ""
        match source:
            case "自身属性" | "目标属性":
                reference = str(node.get("属性"))
                # 「目标属性」原来没给 owner，渲染成「的血气上限×10%」——缺主语。
                # 目标是谁由节点自己的「目标」决定，语义仍是「谁的哪项属性」。
                owner = "自身" if source == "自身属性" else self._display_target(node.get("目标"))
                # 归属是「全体/敌方全体/友方全体」这类循环范围时，数值按「每个目标」
                # 各自算；句首「对全体」已经点明循环，数值里再写「全体的」就叠字
                # （「对全体造成全体的血气上限×3%」）。改用代词「其」补位，和遍历体
                # 「对其」同一套指代（`_damage_fields` 里「当前目标」→「其」）。
                if source == "目标属性" and isinstance(owner, TargetSelection) and str(owner.scope).endswith("全体"):
                    owner = "其"
            case "构筑计量":
                reference = self._strip_card_prefix(self._counter_display(node.get("计量")))
            case "状态层数":
                reference = str(node.get("状态"))
            case "事件事实":
                reference = str(node.get("事实"))
            case "战斗记录" | "保存结果":
                reference = self._strip_card_prefix(str(node.get("名称")))
            case "行动条":
                owner = "自身"
            case "技能冷却":
                selector = node.get("技能")
                reference = self._skill_selection(selector) if _is_nodes(selector) else "全部技能"
            case "本次数值":
                pass
            case _:
                scope, timing, resource = source[:2], source[2:-2], source[-2:]
                if scope in ("自身", "目标") and timing in ("当前", "已损失") and resource in (
                    "血气", "精神", "护盾", "神魂",
                ):
                    kind = "当前资源" if timing == "当前" else "损失资源"
                    if scope == "自身":
                        owner = "自身"
                    reference = resource
                else:
                    kind = "未知来源"
                    reference = self._flag("读取数值.来源", source)
        percent = node.get("百分比")
        minimum = node.get("最低值") if source != "构筑计量" else None
        maximum = node.get("最高值") if source != "构筑计量" else None
        return ValueRead(
            kind, owner, reference, _format_number(percent) if percent is not None else "",
            _format_number(minimum) if minimum is not None else "",
            _format_number(maximum) if maximum is not None else "",
        )

    def _ability_read_value(self, node: Mapping) -> str:
        return self._read_value_fields(node).text()

    def _calculate_fields(self, node: Mapping) -> ValueCalculation:
        minimum = node.get("最低值")
        maximum = node.get("最高值")
        return ValueCalculation(
            self._display_value(node.get("左值")),
            self._display_value(node.get("右值")),
            str(node.get("方式") or ""),
            _format_number(minimum) if minimum is not None else "",
            _format_number(maximum) if maximum is not None else "",
        )

    def _ability_compute_value(self, node: Mapping) -> str:
        return self._calculate_fields(node).text()

    def _ability_random_value(self, node: Mapping) -> str:
        return str(self._display_value(node))

    def _ability_aggregate_value(self, node: Mapping) -> str:
        return str(self._display_value(node))

        # —— 效果 ——————————————————————————————————————————————

    def _damage_fields(
        self, node: Mapping, *, double: bool = False, bullet_prefix: str | None = None,
    ) -> DamageEffect:
        coefficients = not double and ("攻击系数" in node or "神识系数" in node)
        target = self._display_target(node.get("目标"))
        # 遍历体内「当前目标」指的就是本轮那一个，逐行重复「对当前目标造成」
        # 六遍只是噪音；万智牌/游戏王的写法都是「对其」。遍历外不改，
        # 那里「当前目标」是玩家锁定的那个，省掉会失去指代。
        if self._ranked_meters and str(target) == "当前目标":
            target = "其"
        # `事件来源` 是引擎取值词，跟「触发技能」统一叫触发者。
        if str(target) == "事件来源":
            target = "触发者"
        # 「对敌方全体…(最多2个目标)」两句在打架：全体和上限同时出现，玩家不知道
        # 到底打几个。有上限时直接写「至多N名」，「全体」这层就由括号接管。
        cap = int(node.get("最多目标", 0) or 0)
        if cap and str(target).endswith("全体"):
            target = f"至多{cap}名{str(target)[:-2]}"
        value = self._display_value(node.get("数值")) if not coefficients else ""
        form = node.get("伤害形式")
        # `资源` 缺省就是血气（`mechanics` 的缺省），写出来是噪音；神魂 / 精神 / 护盾
        # 必须写，否则一条打神魂的伤害句和打气血的完全同形。
        resource = str(node.get("资源") or "")
        if resource == "血气":
            resource = ""
        attack = float(node.get("攻击系数", 0) or 0) if coefficients else 0
        soul = float(node.get("神识系数", 0) or 0) if coefficients else 0
        falloff = float(node.get("群体衰减", 1.0) or 1.0)
        overflow = float(node.get("溢出比例", 0) or 0)
        return DamageEffect(
            target=target,
            value=value,
            form=str(form) if form and form != "普通" else "",
            double=double,
            coefficients=coefficients,
            attack=_format_number(attack) if attack else "",
            soul=_format_number(soul) if soul else "",
            ignore_defense=not double and node.get("防御规则") == "无视防御",
            # 暴击、格挡默认生效；只有数据显式关掉才印「不可暴击」「不可格挡」。
            critical=not double and node.get("能否暴击", True) is not False,
            blockable=not double and node.get("能否格挡", True) is not False,
            unblockable="能否格挡" in node and not bool(node.get("能否格挡")),
            uncritical="能否暴击" in node and not bool(node.get("能否暴击")),
            # 闪避、暴击、格挡都是常驻机制，默认生效，卡面不写。
            # 只有作者显式关掉才标「不可闪避」，那才是构筑取舍。
            unavoidable="能否闪避" in node and not bool(node.get("能否闪避")),
            limit=int(node.get("最多目标", 0) or 0),
            falloff=_format_number(falloff) if falloff < 1 else "",
            overflow=_format_number(overflow) if overflow > 0 else "",
            bullet_prefix=bullet_prefix,
            resource=resource,
        )

    def _ability_deal_damage(self, node: Mapping) -> str:
        return self._damage_fields(node).text()

    def _ability_double_damage_text(self, node: Mapping) -> str:
        return self._damage_fields(node, double=True).text()

    def _resource_fields(
        self, node: Mapping, mode: str, *, bullet_prefix: str | None = None,
    ) -> ResourceEffect:
        target = self._display_target(node.get("目标"))
        value = self._display_value(node.get("数值"))
        if mode != "设置资源" and str(target) == "自身":
            value = _without_self_prefix(value)
        limit = 0
        falloff = total_limit = ""
        if mode == "恢复资源":
            limit = int(node.get("最多目标", 0) or 0)
            ratio = float(node.get("群体衰减", 1.0) or 1.0)
            cap = float(node.get("总量上限", 0) or 0)
            falloff = _format_number(ratio) if ratio < 1 else ""
            total_limit = _format_number(cap) if cap > 0 else ""
        shortfall = node.get("不足时是否失败")
        return ResourceEffect(
            mode, target, str(node.get("资源")), value, limit, falloff, total_limit,
            shortfall if isinstance(shortfall, bool) else None, bullet_prefix,
        )

    def _ability_restore_resource(self, node: Mapping) -> str:
        return self._resource_fields(node, "恢复资源").text()

    def _ability_spend_resource(self, node: Mapping) -> str:
        return self._resource_fields(node, "消耗资源").text()

    def _ability_set_resource(self, node: Mapping) -> str:
        return self._resource_fields(node, "设置资源").text()

    def _ability_transfer_resource(self, node: Mapping) -> str:
        return self._atomic_change(node, "转移资源").text()

    def _add_status_fields(
        self, node: Mapping, *, bullet_prefix: str | None = None,
    ) -> AddStatusEffect:
        target = self._display_target(node.get("目标"))
        # 跟 `造成伤害` 一致：有上限时目标写「至多N名」，「全体」由这个上限接管。
        raw_cap = int(node.get("最多目标", 0) or 0)
        cap_in_target = False
        if raw_cap and str(target).endswith("全体"):
            target = f"至多{raw_cap}名{str(target)[:-2]}"
            cap_in_target = True  # 目标里已经写了「至多N名」，括号里不必再说一遍
        holder = node.get("状态") if isinstance(node.get("状态"), Mapping) else {}
        # 定义里的缺省是「状态承受者行动」：作者不写就是按行动计。
        unit = str(holder.get("持续单位") or "状态承受者行动")
        remaining = holder.get("剩余行动")
        duration = owner = ""
        if unit == "状态承受者行动":
            unit = ""
            # 缺省就是「1 次行动」。不写出来，玩家会以为和旁边那条「整场战斗」一样，
            # 实际上下次行动结束就没了——两者强度差一个数量级。
            duration = _format_number(remaining if remaining is not None else 1)
            owner = "自身" if str(target) == "自身" else "目标"
        elif unit != "整场战斗" and remaining is not None:
            duration = _format_number(remaining)
        falloff = float(node.get("群体衰减", 1.0) or 1.0)
        rule = self.controls.get(str(holder.get("控制类型") or ""), {})
        stack_limit = holder.get("层数上限")
        return AddStatusEffect(
            target=target,
            name=str(holder.get("名称") or holder.get("控制类型")),
            limit=0 if cap_in_target else raw_cap,
            duration_unit=unit,
            duration=duration,
            duration_owner=owner,
            falloff=_format_number(falloff) if falloff < 1 else "",
            controlled=bool(holder.get("是否控制") or holder.get("控制类型")),
            control_description=str(rule["说明"]) if rule.get("说明") else "",
            action_limits=self._status_action_limits(holder),
            stack_limit=_format_number(stack_limit) if stack_limit is not None else "",
            stacks=max(1, int(holder.get("层数") or 1)),
            attributes=self._status_attributes(holder),
            bullet_prefix=bullet_prefix,
            listener=self._status_listener_text(holder),
        )

    @staticmethod
    def _status_action_limits(holder: Mapping) -> tuple[str, ...]:
        return tuple(ACTION_LIMIT_PHRASES.get(str(item), str(item)) for item in holder.get("行动限制") or ())

    def _status_attributes(self, holder: Mapping) -> tuple[StatusAttributeChange, ...]:
        return tuple(
            self._attribute_fields(key, value, force_percent=field == "效果")
            for field in ("属性", "效果")
            if isinstance(values := holder.get(field), Mapping)
            for key, value in values.items()
        )

    def status_effect_summary(self, holder: Mapping) -> str:
        """只解释状态效果，如「暴击率降低3个百分点」，不重述施加和时长。"""
        parts = []
        if limits := self._status_action_limits(holder):
            parts.append("无法" + "、".join(limits))
        if listener := self._status_listener_text(holder):
            parts.append(listener)
        parts.extend(attribute.text(precise=True) for attribute in self._status_attributes(holder))
        return "；".join(parts)

    def _ability_add_status(self, node: Mapping) -> str:
        return self._add_status_fields(node).text()

    def _status_listener_text(self, holder: Mapping) -> str:
        """状态自带监听压成一句，附在状态名后面。

        `添加状态` 的状态定义里能挂 `监听`（例：`青莲灼烧` 每次行动开始时结算持续伤害）。
        不写出来，玩家看到的只有「施加[青莲灼烧](持续2次行动)」——状态做什么全靠猜。

        **只展开一层**：状态里再套状态时不再往下走，否则两个状态互相挂监听就没有底。
        """

        listeners = holder.get("监听")
        if self._status_depth:
            return ""
        if not isinstance(listeners, Sequence) or isinstance(listeners, (str, bytes)):
            return ""
        clauses = []
        for node in listeners:
            if not isinstance(node, Mapping):
                continue
            clause = self._status_listener_clause(node)
            if clause:
                clauses.append(clause)
        # 多条监听是并列关系（各自独立触发），用 `;` 分开；同一监听内的多个效果才是先后。
        return ";".join(clauses)

    def _status_listener_clause(self, node: Mapping) -> str:
        body = self._status_listener_effects(node.get("效果"))
        if not body:
            return ""
        judge = self._listener_judge(node.get("条件"))
        return f"{self._status_trigger(node)}{judge}{body}"

    def _listener_judge(self, conditions: object) -> str:
        """监听条件读成 `若A且B,`；没有条件就不占字。"""

        if not isinstance(conditions, Sequence) or isinstance(conditions, (str, bytes)):
            return ""
        texts = []
        for condition in conditions:
            rendered = self._listener_condition(condition)
            text = rendered if isinstance(rendered, str) else rendered.text()
            if text:
                texts.append(text)
        return f"若{'且'.join(texts)}," if texts else ""

    def _status_trigger(self, node: Mapping) -> str:
        """状态监听说时机的措辞。

        `_listener_trigger` 写的是「每当自身……」，那是**卡牌主人**的主语；状态上的
        「自身」是**状态持有者**，`青莲灼烧` 长在敌方身上时两者方向正好相反。所以
        持有者自己作当事人时把时机写成状语（`行动开始时…`），主语留给紧随的效果句
        （`受到…`）；当事人不是持有者时保留完整写法，不猜。
        """

        event = str(node.get("事件") or "")
        phrase = event_phrase(event)
        if phrase is None:
            return self._flag("事件", event)
        observer = str(node.get("观察角色") or "来源")
        camp = str(node.get("阵营关系") or "")
        if camp in ("", "自身") and observer in ("行动者", "承受者"):
            return phrase
        return _listener_trigger(ListenerDisplay(observer, camp, phrase, (), (), (), event))

    def _status_listener_effects(self, nodes: object) -> str:
        """监听里的效果：伤害句改成「持有者受到」，其余沿用卡面原写法。"""

        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return ""
        parts: list[str] = []
        self._status_depth += 1
        try:
            for node in nodes:
                if not isinstance(node, Mapping):
                    continue
                text = self._status_effect(node)
                if text:
                    parts.append(text)
        finally:
            self._status_depth -= 1
        return ",再".join(parts)

    def _status_effect(self, node: Mapping) -> str:
        """一条状态监听效果。

        伤害句不能照搬「对当前目标造成…」：状态监听由引擎按
        `_run_effects(context, owner, frame.target, …)` 派发，而 `行动开始` 的
        `frame.target` 就是行动者本人——**状态持有者自己挨打**。写成「对当前目标
        造成」玩家会以为每次行动去打别人，方向反了（`玩家语言映射.md` A 组）。
        """

        ability = str(node.get("能力") or "")
        if ability in ("造成伤害", "双资源伤害"):
            fields = self._damage_fields(node, double=ability == "双资源伤害")
            if str(fields.target) == RANGE_PHRASES.get(DEFAULT_TARGET_SCOPE, DEFAULT_TARGET_SCOPE):
                details = fields.details_text()
                return f"受到{fields.body()}" + (f",{details}" if details else "")
        return self._effect(node)

    @staticmethod
    def _attribute_fields(key: object, value: object, *, force_percent: bool = False) -> StatusAttributeChange:
        name = str(key)
        number = float(value)
        base = is_base_attribute(name)
        return StatusAttributeChange(
            name, _format_number(abs(number)), not number >= 0,
            force_percent or not base, percentage_points=not base,
        )

    def _attribute_change(self, key: object, value: object) -> str:
        return self._attribute_fields(key, value).text()

    def _percent_attribute_change(self, key: object, value: object) -> str:
        """效果一律带 %，基础属性也一样。"""

        return self._attribute_fields(key, value, force_percent=True).text()

    def _ability_remove_status(self, node: Mapping) -> str:
        return self._atomic_change(node, "移除状态").text()

    def _ability_change_status_stacks(self, node: Mapping) -> str:
        """方向由 `方式` 决定。渲染措辞仍沿用「+N层」/「消耗N层」。

        **层数 ≥ 这个状态的层数上限时写「全部层数」**：数据里用 `101` / `1000` 这种
        「比上限还大」的数表示「有多少扣多少」，但正文写成「101层（不足则按实际值结算）」
        读起来像在精确扣 101 层。
        """

        state_ = self._select_status(node["状态"])
        if str(node.get("方式") or "增加") == "减少":
            if self._consumes_all(node):
                return f"消耗{state_ }全部层数"
            # 层数不够就不会发生，这是常识；写「(不足则本次不结算)」反而像在承诺
            # 「可以放，只是不生效」，跟前面「层数达到N时」互相打架。
            return f"消耗{state_ }{_format_number (node .get ('层数'))}层"
        return f"{state_ }+{_format_number (node .get ('层数'))}层"

    def _consumes_all(self, node: Mapping) -> bool:
        """这一步是不是「有多少扣多少」。"""

        stacks = node.get("层数")
        if not isinstance(stacks, (int, float)) or isinstance(stacks, bool):
            return False
        choice = node.get("状态")
        label_ = choice.get("名称") if isinstance(choice, Mapping) else choice
        entry_ = self.statuses.get(str(label_) or "") or {}
        limit = entry_.get("层数上限")
        if not isinstance(limit, (int, float)) or isinstance(limit, bool):
            return False
        return float(stacks) >= float(limit)

    def _ability_change_status_duration(self, node: Mapping) -> str:
        """方向由 `方式` 决定：增加 → 延长，减少 → 缩短。"""

        state_ = self._select_status(node["状态"])
        action_ = "缩短" if str(node.get("方式") or "增加") == "减少" else "延长"
        return f"{state_ }{action_ }{_format_number (node .get ('持续数值'))}次行动"

    def _ability_copy_status(self, node: Mapping) -> str:
        return f"将{self ._select_status (node ['状态'])}复制给{self ._target (node .get ('接收目标'))}"

    def _ability_transfer_status(self, node: Mapping) -> str:
        return f"将{self ._select_status (node ['状态'])}转移给{self ._target (node .get ('接收目标'))}"

    def _action_gauge_fields(self, node: Mapping, *, bullet_prefix: str | None = None) -> ActionGaugeEffect:
        return ActionGaugeEffect(
            self._display_target(node.get("目标")),
            self._display_value(node.get("数值")),
            str(node.get("方式") or ""),
            bool(node.get("控制类型")),
            bullet_prefix,
        )

    def _ability_change_action_gauge(self, node: Mapping) -> str:
        return self._action_gauge_fields(node).text()

    def _atomic_change(
        self, node: Mapping, kind: str, *, bullet_prefix: str | None = None,
    ) -> AtomicChange:
        if kind == "移除状态":
            return AtomicChange(kind, self._status_selection(node["状态"]), bullet_prefix=bullet_prefix)
        if kind == "取消事件":
            return AtomicChange(kind, "", bullet_prefix=bullet_prefix)
        if kind in ("转移资源", "复制技能"):
            source = self._display_target(node.get("来源目标"))
            # `事件来源` 是引擎取值词，跟触发技能统一叫触发者。
            if str(source) == "事件来源":
                source = "触发者"
            destination = self._display_target(node.get("接收目标"))
            resource = kind == "转移资源"
            return AtomicChange(
                kind, str(node.get("来源资源")) if resource else self._skill_selection(node["技能"]),
                target=source, destination=destination,
                value=self._display_value(node.get("数值")) if resource else "", bullet_prefix=bullet_prefix,
            )
        if kind == "修改事件数值":
            return AtomicChange(
                kind, "", mode=str(node.get("方式") or ""),
                value=self._display_value(node.get("数值")), bullet_prefix=bullet_prefix,
            )
        if kind == "修改事件目标":
            return AtomicChange(kind, "", target=self._display_target(node.get("目标")), bullet_prefix=bullet_prefix)
        if kind == "修改行动意图":
            field = str(node.get("字段") or "")
            target = node.get("目标")
            return AtomicChange(
                kind, self._skill_selection(node["技能"]) if field == "技能" else "",
                target=self._display_target(target) if field == "目标" and target else "本次事件的目标",
                mode=field, value=str(node.get("值") or "指定行动") if field == "行动" else "",
                default_value=bool(node.get("控制类型")), bullet_prefix=bullet_prefix,
            )
        if kind == "转移伤害":
            return AtomicChange(
                kind, "", target=self._display_target(node.get("目标")),
                value=self._display_value(node.get("数值")), bullet_prefix=bullet_prefix,
            )
        if kind == "追加攻击":
            target = self._display_target(node.get("目标"))
            return AtomicChange(
                # 全篇同一个受事者有五种叫法（其/触发者/伤害来源/当前目标/该角色）。
                # 「触发者」已经被用在「对触发者施展」里，统一到它。
                kind, "", target="触发者" if str(target) == "事件来源" else target,
                # 只取系数部分（`0.15倍攻击+0.2倍神识`）。`body()` 自带「的伤害」，
                # 而 `details_text()` 里的「不可闪避」是普通伤害的判定，追加攻击不吃判定。
                value=self._damage_fields(node).body().removesuffix("的伤害"),
                bullet_prefix=bullet_prefix,
            )
        mode = str(node.get("方式") or "")
        raw = node.get("数值")
        if kind == "修改技能冷却":
            target = self._display_target(node.get("目标"))
            skill = self._skill_selection(node["技能"])
            default = raw is None and mode not in ("设置", "清空")
            return AtomicChange(
                kind, skill, target=target, mode=mode,
                value="" if default or mode == "清空" else self._display_value(raw),
                default_value=default, bullet_prefix=bullet_prefix,
            )
        reference = self._counter_display(node.get("计量"))
        value = "" if mode == "清空" else self._display_value(raw)
        limit = node.get("最高值")
        shortfall = node.get("不足时是否失败")
        return AtomicChange(
            kind, reference, mode=mode, value=value,
            limit=_format_number(limit) if mode != "清空" and limit is not None else "",
            shortfall=shortfall if isinstance(shortfall, bool) else None,
            bullet_prefix=bullet_prefix,
        )

    def _ability_change_skill_cooldown(self, node: Mapping) -> str:
        return self._atomic_change(node, "修改技能冷却").text()

    def _ability_change_build_meter(self, node: Mapping) -> str:
        return self._atomic_change(node, "修改构筑计量").text()

    def _ability_extra_attack(self, node: Mapping) -> str:
        return self._atomic_change(node, "追加攻击").text()

    def _ability_overflow_convert(self, node: Mapping) -> str:
        source = str(node.get("来源属性") or "")
        target = str(node.get("目标属性") or "")
        percent = _percent(float(node.get("转化比例", 1.0)) * 100)
        return f"{source }超出最高有效值的部分,按{percent }折成{target }"

    def _ability_attribute_convert(self, node: Mapping) -> str:
        source = str(node.get("来源属性") or "")
        target = str(node.get("目标属性") or "")
        percent = _percent(float(node.get("转化比例", 1.0)) * 100)
        return f"{source }按{percent }转成{target }"

    def _ability_percentage_bonus(self, node: Mapping) -> str:
        return _percentage_bonus_text(node.get("属性"), node.get("百分比"))

    def _ability_derived_percentage(self, node: Mapping) -> str:
        # 兵势档位的实时派生：属性按百分点放大（全库只有武器用，见 engine 注释）。
        # 口径跟「百分比加成」不同——这里直写「属性 +N%」，不写「提升N%属性」，
        # 因为兵势档位是「行动开始清空重算」的动态值，玩家看的是当前档位加了多少。
        return f"{node.get('属性')} +{_percent(node.get('百分比'))}"

    def _ability_fixed_break(self, node: Mapping) -> str:
        del node
        return "造成的伤害无视护盾"

    def _ability_fixed_damage(self, node: Mapping) -> str:
        return self._fixed_damage_text(FixedDamageRule.from_definition(node))

    def _fixed_damage_text(self, rule: FixedDamageRule) -> str:
        condition = rule.condition
        parts = []
        if condition.gender:
            parts.append(f"性别为{condition.gender}")
        if condition.status:
            parts.append(f"带{condition.status}")
        if condition.status_category:
            parts.append(f"带{condition.status_category}状态")
        if condition.has_shield is not None:
            parts.append("有护盾" if condition.has_shield else "没有护盾")
        if condition.health_ratio_at_most is not None:
            parts.append(f"血气不高于{_percent(condition.health_ratio_at_most * 100)}")
        if condition.health_ratio_at_least is not None:
            parts.append(f"血气不低于{_percent(condition.health_ratio_at_least * 100)}")
        if condition.level_above_source:
            parts.append("等级高于自身")
        target = "且".join(parts)
        return f"对{target + '的' if target else '所有'}目标的伤害×{_format_number(rule.multiplier)}"

    def _ability_transfer_damage(self, node: Mapping) -> str:
        return self._atomic_change(node, "转移伤害").text()

    def _survival_fields(
        self, node: Mapping, kind: str, *, bullet_prefix: str | None = None,
    ) -> SurvivalEffect:
        if kind == "撤销行动":
            return SurvivalEffect(kind, "", (), bullet_prefix)
        revive = kind == "复活"
        target = self._display_target(node.get("目标")) if revive else ""
        fields = (
            (("血气", "血气百分比"), ("精神", "精神百分比"))
            if revive else (("血气", "保留血气"), ("神魂", "保留神魂"))
        )
        resources = tuple(
            (name, _format_number(value))
            for name, field in fields
            if (value := node.get(field)) is not None
        )
        return SurvivalEffect(kind, target, resources, bullet_prefix)

    def _ability_resist_lethal_damage(self, node: Mapping) -> str:
        return self._survival_fields(node, "抵挡致命伤害").text()

    def _ability_cancel_action(self, node: Mapping) -> str:
        return self._survival_fields(node, "撤销行动").text()

    def _ability_revive(self, node: Mapping) -> str:
        return self._survival_fields(node, "复活").text()

    def _ability_modify_event_value(self, node: Mapping) -> str:
        return self._atomic_change(node, "修改事件数值").text()

    def _ability_modify_event_target(self, node: Mapping) -> str:
        return self._atomic_change(node, "修改事件目标").text()

    def _ability_modify_event_tags(self, node: Mapping) -> str:
        way = {"添加": "添加", "移除": "移除", "设置": "设为"}.get(
            str(node.get("方式") or ""), str(node.get("方式") or "")
        )
        labels = node.get("事件标签")
        rendered = (
            _join([f"[{item }]" for item in labels])
            if isinstance(labels, Sequence)
            else ""
        )
        return f"给伤害{way}标签:{rendered }"

    def _ability_cancel_event(self, node: Mapping) -> str:
        return self._atomic_change(node, "取消事件").text()

    def _pay_cost_fields(
        self, node: Mapping, *, bullet_prefix: str | None = None,
    ) -> PayCostEffect:
        kind = str(node.get("代价类型") or "")
        amount = node.get("数值")
        reference = value = ""
        match kind:
            case "资源":
                reference = str(node.get("资源"))
            case "状态层数":
                reference = self._status_selection(node.get("状态"))
            case "技能冷却":
                reference = self._skill_selection(node.get("技能"))
            case "行动条":
                pass
            case _:
                reference = self._flag("支付代价.代价类型", kind)
        if kind in ("资源", "状态层数", "行动条", "技能冷却"):
            value = self._display_value(amount if amount is not None else 0)
        shortfall = node.get("不足时是否失败")
        return PayCostEffect(
            kind, reference, value, shortfall if isinstance(shortfall, bool) else None, bullet_prefix,
        )

    def _ability_pay_cost(self, node: Mapping) -> str:
        return self._pay_cost_fields(node).text()

    def _trigger_skill_fields(
        self, node: Mapping, *, bullet_prefix: str | None = None,
    ) -> TriggerSkillEffect:
        target = self._display_target(node.get("目标"))
        skill = self._skill_selection(node.get("技能"))
        # 被触发的技能在本卡里已有正文时，「施展[X]」跟那条正文说的是同一件事，
        # 等于「我打你，效果是打你」。不管打谁，都直接把它做了什么是说出来。
        body = self._referenced_skill_body(skill)
        if body:
            # 被触发技能自己写着「若X则Y」，而监听条件已经是同一个 X——
            # 展开后前半句会在括号里再说一遍。这里只留下动作。
            body = _strip_leading_condition(body)
            return TriggerSkillEffect(
                str(target), skill, False, False, bullet_prefix, body,
                inline_effect=True,
            )
        return TriggerSkillEffect(
            # 同一个概念别用两套词：`事件来源` 是触发者、`事件承受者` 是挨打的那个。
            # 两者都是受事者，句子用「对…施展」；只留一个「其」指代本轮对象。
            {"事件来源": "触发者", "事件承受者": "其", "该角色": "其"}.get(
                str(target), target,
            ),
            skill,
            bool(node.get("忽略代价")),
            bool(node.get("忽略冷却")),
            bullet_prefix,
            self._skill_summary(skill),
        )

    def _referenced_skill_body(self, skill: object) -> str:
        """被触发技能「做了什么」，用于自身触发时内联展开；查不到或太复杂返回空。"""

        name = str(skill).strip().strip("[]")
        abilities = self.entity.get("效果") if isinstance(self.entity, Mapping) else None
        for ability in abilities or ():
            if not isinstance(ability, Mapping) or ability.get("名称") != name:
                continue
            effects = ability.get("效果")
            if isinstance(effects, Mapping):
                effects = [effects]
            parts: list[str] = []
            previous: object = None
            for effect in effects or ():
                if not isinstance(effect, Mapping):
                    return ""
                if effect.get("能力") in ("记录战斗事实", "修改构筑计量"):
                    continue
                text = self._effect(effect)
                # 多行（嵌套分支）不内联，让玩家去读上面那条。
                if not text or "\n" in text or "●" in text:
                    return ""
                # 跟成句路径一样去掉重复的目标上限：正文里已经写了「至多N名」。
                if int(effect.get("最多目标") or 0):
                    text = self._drop_target_cap_text(text)
                # 可叠层状态标层数，读 `状态.层数`（不再靠重复折叠）。
                if effect.get("能力") == "添加状态" and _is_stackable(effect):
                    holder = effect.get("状态") if isinstance(effect.get("状态"), Mapping) else {}
                    text = _attach_repeat(text, max(1, int(holder.get("层数") or 1)))
                # 跟主动一样：同一目标收成「并对其」，换了目标写「同时」。
                # 「自身」不参与（见 _require_sequence 同款注释）。
                if previous is not None and not _is_self_target(effect.get("目标")):
                    if effect.get("目标") == previous:
                        text = re.sub(
                            r"^对[^,造成的施加恢复消耗移除]{1,12}(?=造成|施加|恢复|消耗|移除)",
                            "并对其", text.strip(), count=1,
                        )
                    else:
                        text = re.sub(r"^对(?!其)", "同时对", text.strip(), count=1)
                if effect.get("目标") is not None and not _is_self_target(effect.get("目标")):
                    previous = effect.get("目标")
                parts.append(text.strip())
            return ",".join(parts)
        return ""

    def _skill_summary(self, skill: object) -> str:
        """被调技能的摘要：只在**本卡没写过它**时附。

        被调技能在本卡已经单独成条（`①[三千雷动]` 下面就是它的正文）时，触发段再抄
        一遍摘要，玩家会读成「做两次」——「令自身施展[三千雷动],自身行动延后25点」
        紧跟在「①[三千雷动] 自身行动延后25点」后面就是这么来的。
        跨卡引用（本卡查不到定义）查不到就留空，不编。
        """

        name = str(skill).strip()
        if name.startswith("[") and name.endswith("]"):
            name = name[1:-1]
        abilities = self.entity.get("效果") if isinstance(self.entity, Mapping) else None
        #: 只记账、不产生可见结果的效果，当摘要没有信息量。
        bookkeeping = {"记录战斗事实", "修改构筑计量", "触发技能"}
        for ability in abilities or ():
            if not isinstance(ability, Mapping) or ability.get("名称") != name:
                continue
            if is_active_node_type(ability.get("类型")):
                # 卡上已有独立的技能条目：这些效果在 `①[名称]` 下面已经排过一遍
                # （有的按分条排版，措辞与本摘要的内联写法不完全同形，但说的是同一件事，
                # 玩家照样会读成做两次），不再重复。
                return ""
            effects = ability.get("效果")
            if isinstance(effects, Mapping):
                effects = [effects]
            rows = [e for e in (effects or ()) if isinstance(e, Mapping)]
            # 先找有实际结果的（伤害、恢复、状态），都没有才退回第一条，
            # 否则会把「[护体已用]设为1」这种记账当成技能说明。
            ordered = [e for e in rows if e.get("能力") not in bookkeeping] + rows
            for effect in ordered:
                text = self._effect(effect)
                if text:
                    return text.splitlines()[0]
        return ""

    def _ability_trigger_skill(self, node: Mapping) -> str:
        return self._trigger_skill_fields(node).text()

    def _ability_record_combat_fact(self, node: Mapping) -> str:
        """「把当时的某个值记进一份历史」。

        原句式 `记录{owner}的[史]为[值]（追加）（保留8条）` 读起来像
        「把值赋给史」，实际是**追加一条当时的快照**；两个括号挤在一起也分不清
        哪个是方式、哪个是保留上限。改成一句能读懂的：
        `将当时的[太乙归元]追加记入自身的[逆生史]（只留最近8条）`。
        """

        # 引擎的缺省：`归属` 省略 = 效果来源自己（`_ability_record_fact` 取 `[source]`）；
        # `方式` 省略 = 追加。两者都照引擎写，不另立说法。
        owner = self._target(node.get("归属")) if node.get("归属") else "自身"
        # 只用来数「第几名」的计量不上卡面：下面的 `●第1名` / `●第2名` 已经把
        # 它表达清楚了，再把「[段序]解除」「[段序]+1」印出来就是账本泄漏。
        if str(node.get("名称") or "") in self._ranked_meters:
            return ""
        way = {
            "追加": "追加记入",
            "覆盖": "设为",
            "累加": "累加",
            "清空": "清空",
        }.get(str(node.get("方式") or "追加"), "记入")
        value = node.get("值")
        # 「当时的」只对**读取出来的量**成立（读计量/读血气…）；值是常量时不能这么说
        # （实测战丹写成「将当时的1累加进…」不通）。
        is_read = isinstance(value, Mapping) and value.get("能力") == "读取数值"
        name_ = node.get("名称")
        # 句式统一成「谁的那个量 做什么 多少」：原来「把1覆盖为自身的[X]」是
        # 英文语序直译，读起来像把 1 搬进了某个槽。
        amount = f"当时的{self._value(value)}" if is_read else self._value(value)
        # 「自身的[X]清零」里「自身」是默认主语；卡面本来就在讲自己的计量，
        # 省掉后读作「[X]清零」。归属是别人时仍写全。
        prefix = f"{owner}的" if str(owner) != "自身" else ""
        # 计量名前面常带卡名前缀（`炎帝·焚诀蓄势`），而卡面整页都在讲这个人的功法，
        # 前缀每行重复一遍只是噪音；卡名首段与之相同时去掉。
        label = self._strip_card_prefix(str(name_))
        amount_text = str(amount).strip()
        if value is None:
            text = f"{prefix}[{label}]{way}"
        elif way == "设为" and amount_text in ("0", "0.0"):
            # 「设为0」多半是这件事翻篇了。但**记为0**和**清除标记**是两种语义：
            # 要玩家读到「解除」而不是一个数字。
            text = f"{prefix}[{label}]解除"
        elif way == "设为" and amount_text == "1":
            # 0/1 的标记型计量，玩家关心的是「有还是没有」，不是数字。
            text = f"{prefix}[{label}]获得"
        elif way == "累加":
            text = f"{prefix}[{label}]+{amount_text}"
        elif way == "追加记入":
            text = f"将{amount}追加记入{prefix}[{label}]"
        else:
            text = f"{prefix}[{label}]{way}{amount}"
        if node.get("保留数量") is not None:
            text += f"(只留最近{_format_number (node ['保留数量'])}条)"
        return text

    def _ability_modify_battle_relation(self, node: Mapping) -> str:
        # 引擎的缺省：`方式` 省略 = 建立（`_ability_modify_relation`），不是解除。
        way = "解除" if str(node.get("方式") or "建立") == "解除" else "建立"
        left = self._target(node.get("一方"))
        right = self._target(node.get("另一方"))
        return f"在{left }与{right }之间{way }关联[{node .get ('名称')}]"

    def _ability_modify_skill(self, node: Mapping) -> str:
        target = self._target(node.get("目标"))
        skill = self._select_skill(node["技能"])
        way = {"设置": "设为", "增加": "增加", "减少": "减少", "追加": "追加"}.get(
            str(node.get("方式") or ""), "设为"
        )
        return f"将{target }的{skill }的{node .get ('字段')}{way }{self ._value (node .get ('值'))}"

    def _ability_copy_skill(self, node: Mapping) -> str:
        return self._atomic_change(node, "复制技能").text()

    def _ability_modify_action_intent(self, node: Mapping) -> str:
        return self._atomic_change(node, "修改行动意图").text()

    def _ability_convert_event(self, node: Mapping) -> str:
        return f"将本次事件转化为{node .get ('事件')}"

    def _ability_modify_check(self, node: Mapping) -> str:
        way = {
            "必定成功": "必定成功",
            "必定失败": "必定失败",
            "反转": "结果反转",
            "重掷取优": "重掷取优",
        }.get(str(node.get("方式") or ""), str(node.get("方式") or ""))
        text = f"本次{node .get ('判定')}判定{way }"
        if node.get("次数") is not None:
            text += f"({_format_number (node ['次数'])}次)"
        return text

    def _ability_modify_battle_rule(self, node: Mapping) -> str:
        name = node.get("名称")
        if node.get("方式") == "移除":
            return f"移除战场规则[{name }]"
        body = node.get("规则")
        inner = ""
        if isinstance(body, Mapping):
            listeners = body.get("监听")
            if isinstance(listeners, Sequence) and not isinstance(
                listeners, (str, bytes)
            ):
                clauses = [
                    ";".join(self._listener(item))
                    for item in listeners
                    if isinstance(item, Mapping)
                ]
                if clauses:
                    inner = "(" + ";".join(clauses) + ")"
        return f"添加战场规则[{name }]" + (f":{inner }" if inner else "")

    def _ability_save_result(self, node: Mapping) -> str:
        """把某一步的结果存下来给后面用。

        原句 `记为[逆生果]` 没说值从哪来——读的人得自己猜。实际上 `来源`
        只有两种：`上个效果`（141 处）与 `指定值`（13 处）。
        """

        if str(node.get("来源") or "") == "指定值":
            return f"把{self ._value (node .get ('值'))}存为[{node .get ('名称')}]"
        return f"把上一步的结果存为[{node .get ('名称')}]"

    def _form_fields(self, node: Mapping, *, bullet_prefix: str | None = None) -> FormEffect:
        target = self._display_target(node.get("目标"))
        definition = node.get("定义") if isinstance(node.get("定义"), Mapping) else {}
        attributes = tuple(
            self._attribute_fields(key, value, force_percent=field == "百分比变化")
            for field in ("属性变化", "百分比变化")
            if isinstance(values := node.get(field) or definition.get(field), Mapping)
            for key, value in values.items()
        )
        limit = node.get("每场战斗最多切换")
        return FormEffect(
            target, str(node.get("形态")), attributes, bullet_prefix,
            _format_number(limit) if limit is not None else "",
        )

    def _ability_switch_form(self, node: Mapping) -> str:
        return self._form_fields(node).text()

        # 注：读取「施法者自己」的 7 个来源（自身当前X / 自身已损失的X / 自身行动条）
        # 在正文里仍写「自身」。**不要**统一改成「施法者」：那会让 44% 的实体正文变样，
        # 而其中绝大多数是「自身恢复…」这种主语已经写明施法者的句子，加完更拗口
        # （`自身恢复施法者已损失的精神`）。真正的歧义只在「遍历下面读施法者属性」那一
        # 小撮，而那里「自身」紧跟在目标之后、有上下文可循。

    def _ability_change_owner(self, node: Mapping) -> str:
        """名字与后缀不能硬拼。

        原句 `将敌方的阵营改为{阵营}方` 遇上以「方」收尾的名字会叠成
        「改为己方方」（实测 1 处）。把名字放进 `[]`、阵营二字明写，就不会粘。
        """

        target = self._target(node.get("目标"))
        field = str(node.get("字段") or "")
        if node.get("归属目标"):
            return f"将{target }的{field }改到{self ._target (node ['归属目标'])}"
        return f"将{target }的{field }改到[{node .get ('阵营')}]"

    def _ability_replay_effect(self, node: Mapping) -> str:
        # 引擎的缺省：`范围` 省略 = 上个效果（`_ability_replay_effect`）。
        scope = (
            "上一项效果"
            if str(node.get("范围") or "上个效果") == "上个效果"
            else "自身上一项效果"
        )
        target = (
            f",目标改为{self ._target (node ['目标'])}" if node.get("目标") else ""
        )
        ratio = (
            f"({_format_number (node .get ('倍率'))}倍)"
            if node.get("倍率") is not None
            else ""
        )
        return f"重复{scope }{target }{ratio }"

    def _ability_modify_tactic(self, node: Mapping) -> str:
        target = self._target(node.get("目标"))
        way = {"替换": "替换为", "追加": "追加", "清空": "清空"}.get(
            str(node.get("方式") or ""), "替换为"
        )
        if way == "清空":
            return f"清空{target }的战术"
        return f"将{target }的战术{way }{self ._tactics (node .get ('战术'))}"

    def _tactics(self, value: object) -> str:
        """将战术表转换为中文卡面，隐藏容器与只读包装的内部表示。"""

        if value is None:
            return ""
        items = value if isinstance(value, (list, tuple)) else [value]
        return "[" + ",".join(self._tactic(item) for item in items) + "]"

    def _tactic(self, item: object) -> str:
        if isinstance(item, Mapping):
            action = str(item.get("行动") or "")
            order = item.get("目标排序")
            text = action or "—"
            if order:
                text += f"(目标排序:{order })"
            return text
        return str(item)

    def _ability_fixed_attribute_bonus(self, node: Mapping) -> str:
        attributes = node.get("属性")
        if not isinstance(attributes, Mapping):
            return self._flag("固定属性加成", "缺少属性")
        return _join(
            [self._attribute_change(key, value) for key, value in attributes.items()]
        )

        # —— 组合能力 ——————————————————————————————————————————————

    def _ability_sequence(self, node: Mapping) -> str:
        return self._effects(node.get("效果"))

    def _ability_conditional(self, node: Mapping) -> str:
        text = f"若{self ._conditions (node .get ('条件'))},则{self ._block (node .get ('成立效果'))}"
        if node.get("不成立效果"):
            text += f";否则{self ._block (node ['不成立效果'])}"
        return text

    def _ability_random_branch(self, node: Mapping) -> str:
        options = node.get("选项") or ()
        drawn = node.get("抽取数量")
        head = f"随机执行{drawn }项" if drawn else "随机执行1项"
        if node.get("是否放回"):
            head += "(抽取后放回)"
        body = " / ".join(self._effect(item) for item in options)
        return f"{head }({body })"

    def _iterate_sentence(self, node: Mapping) -> str:
        """把「遍历 + 索引分支」压成句子；结构认不出来时返回空串，走原来的列表渲染。

        数据里这类技能是三层固定结构，都能识别：
        1. else-if 链——`不成立效果` 又是 `条件执行` 时，那是下一档，不是「否则」；
        2. 分段索引——`[段序]为N` 是段落标签（读作「第N名」），不是条件；
        3. 同构段合并——结构相同、没有分支的连续段，合一句「第2至4名依次…」。
        """

        # 遍历内只看条件执行链；前面的清零/累加是账本，已经不上卡面。
        head = next(
            (item for item in node.get("效果") or ()
             if isinstance(item, Mapping) and item.get("能力") == "条件执行"),
            None,
        )
        if head is None:
            return ""
        stages: list[tuple[int | None, list[str]]] = []
        current: object = head
        while isinstance(current, Mapping) and current.get("能力") == "条件执行":
            rank = None
            for cond in current.get("条件") or ():
                if self._rank_index(cond):
                    rank = int(cond.get("右值") or 0)
                    break
            stages.append((rank, self._sentence_effects(current.get("成立效果") or ())))
            tail = current.get("不成立效果") or ()
            current = tail[0] if len(tail) == 1 and isinstance(tail[0], Mapping) else None
        if isinstance(current, Mapping):
            stages.append((None, self._sentence_effects([current])))

        # 索引必须从 1 开始且连续，否则不是分段表，别硬压。
        ranks = [rank for rank, _ in stages if rank is not None]
        if not ranks or ranks != list(range(1, len(ranks) + 1)):
            return ""
        if not stages or stages[-1][0] is not None:
            return ""

        def plain(body: list[str]) -> bool:
            return len(body) == 1 and ";" not in body[0] and "," not in body[0]

        lines: list[str] = []
        index = 0
        while index < len(stages):
            rank, body = stages[index]
            if rank is not None and plain(body):
                stop = index
                while (
                    stop + 1 < len(stages)
                    and stages[stop + 1][0] == (stages[stop][0] or 0) + 1
                    and plain(stages[stop + 1][1])
                ):
                    stop += 1
                if stop > index:
                    merged = ",".join(stages[k][1][0] for k in range(index, stop + 1))
                    lines.append(f"第{rank}至{stages[stop][0]}名依次:{merged}")
                    index = stop + 1
                    continue
            label = f"第{rank}名" if rank else "其余"
            if body:
                lines.append(f"{label}:{','.join(body)}")
            index += 1

        if not lines:
            return ""
        scope = self._target(node.get("目标"))
        # 分句符用中文句号：半角 `.` 会和小数点撞车（`0.55` 被切成 `0.` `55`），
        # 输出时再由 `player_text_punctuation` 统一转半角。
        return f"对{scope}逐个结算。" + "。".join(line.rstrip("。") for line in lines)

    def _rank_index(self, cond: object) -> bool:
        """是不是「第几名」的索引条件。"""

        if not isinstance(cond, Mapping) or cond.get("能力") != "数值条件":
            return False
        left = cond.get("左值")
        if not isinstance(left, Mapping) or left.get("来源") != "战斗记录":
            return False
        return self._strip_card_prefix(str(left.get("名称") or "")).endswith("段序")

    def _sentence_effects(self, nodes: object) -> list[str]:
        """效果数组压成短语；只认伤害与状态条件，其他一律放弃（返回空表）。"""

        if not isinstance(nodes, Sequence) or isinstance(nodes, (str, bytes)):
            return []
        parts: list[str] = []
        # 连写两条相同的 `添加状态` 是「叠两层」，成句里收成一条并标 ×N，
        # 否则玩家读到两行一模一样会以为写错了。
        merged: list[tuple[object, int]] = []
        for raw in nodes:
            if (
                merged
                and isinstance(raw, Mapping)
                and isinstance(raw, Mapping)
                and _fingerprint(_without_name(raw)) == _fingerprint(_without_name(merged[-1][0]))
                and raw.get("能力") in ("恢复资源", "造成伤害")
            ):
                merged[-1] = (merged[-1][0], merged[-1][1] + 1)
                continue
            merged.append((raw, 1))
        # 同一技能里连着两条效果指向同一个对象时，第二条起写「对其」，
        # 不再重复「对一名敌方」——那会让玩家以为是各选一次。
        previous_target = ""
        for item, repeat in merged:
            if not isinstance(item, Mapping):
                return []
            kind = item.get("能力")
            if kind == "造成伤害":
                # 伤害本体只有「多少」，句子里还要有「对谁」。
                body = self._sentence_damage(item)
                target = str(self._display_target(item.get("目标")))
                if target == "事件来源":
                    target = "触发者"
                cap = int(item.get("最多目标", 0) or 0)
                if cap and target.endswith("全体"):
                    target = f"至多{cap}名{target[:-2]}"
                # 遍历体内「当前目标」就是本轮那一个，写成「其」；遍历外不改。
                if self._ranked_meters and target == "当前目标":
                    target = "其"
                elif previous_target is not None and item.get("目标") == previous_target:
                    # 跟上一条效果打的是同一个对象，不重复点名。
                    target = "其"
                if item.get("目标") is not None:
                    previous_target = item.get("目标")
                hit = f"对{target}造成{body}" if target else body
                # 连写几条一模一样的伤害，读者第一反应是复制粘贴事故。
                # 每次独立选目标，所以写「连续N次」而不是「对同一目标打N次」。
                parts.append(f"连续{repeat}次,{hit}" if repeat > 1 else hit)
                continue
            if kind == "重复执行" and str(item.get("次数")) in ("1", "1.0"):
                # 「重复1次」是包装：它本来就挂在条件里，执行一次就是执行。
                # 写成「蛊虫达到3层时重复1次,对一名敌方造成…」，玩家要猜重复的是哪一步。
                inner = self._sentence_effects(item.get("效果") or ())
                if not inner:
                    return []
                parts.extend(inner)
                continue
            if kind == "条件执行":
                conds = "且".join(
                    text for text in (self._sentence_condition(c) for c in item.get("条件") or ())
                    if text
                )
                yes = self._sentence_effects(item.get("成立效果") or ())
                no = self._sentence_effects(item.get("不成立效果") or ())
                if not conds or not yes:
                    return []
                # 「层数达到3时一名己方恢复…」中间没逗号会连成一串，条件与结果要断开。
                # 「额外」点明这是在前面的伤害之外再加一段，不是二选一。
                text = f"{conds}时,额外{','.join(yes)}"
                if no:
                    text += f";否则{','.join(no)}"
                parts.append(text)
                continue
            # 其余效果类能力直接用现成渲染，去掉缩进与换行压成一句。
            if item.get("目标") is not None and previous_target is None:
                previous_target = item.get("目标")
            # 结构类（遍历/重复/事务）会产出多行，压不了就整条放弃，
            # 让调用方回退到原来的列表渲染。
            text = self._effect(item)
            if not text or "\n" in text or "●" in text:
                return []
            # 「重复2次:…」这种冒号引导压成逗号，句子才连得上。
            text = text.strip().replace(":", "，", 1)
            # 跟上一条效果打的是同一个对象，把「对一名敌方」收成「并对其」；
            # 换了对象就写「同时对…」，让玩家一眼看出这条换了人。
            # 「自身」不参与（见 _require_sequence 同款注释）。
            if previous_target is not None and not _is_self_target(item.get("目标")):
                if item.get("目标") == previous_target:
                    text = re.sub(
                        r"^对[^,造成的施加恢复消耗移除]{1,12}(?=造成|施加|恢复|消耗|移除)",
                        "并对其", text, count=1,
                    )
                else:
                    text = re.sub(r"^对(?!其)", "同时对", text, count=1)
            if item.get("目标") is not None and not _is_self_target(item.get("目标")):
                previous_target = item.get("目标")
            if kind == "添加状态" and _is_stackable(item):
                # 只有会叠层的状态才需要标「×N」：控制、一次性增益本来就没有层数，
                # 写 `[减速]×1` 会让玩家以为能叠。
                # 层数直接读 `状态.层数`，不再靠「重复 N 条」折叠。
                holder = item.get("状态") if isinstance(item.get("状态"), Mapping) else {}
                text = _attach_repeat(text, max(1, int(holder.get("层数") or 1)))
                parts.append(text)
                continue
            parts.append(text)
        return parts

    @staticmethod
    def _drop_target_cap_text(text: str) -> str:
        """整句文本里去掉 `最多N个目标`，别碰「第2个起每目标」。

        限定在括号里（`…(最多2个目标,第2个起每目标×0.7)`），按顶层逗号切不开，
        要连括号内的分隔一起切。
        """

        def clean(chunk: str) -> str:
            return ",".join(
                part for part in chunk.split(",") if not part.strip().startswith("最多")
            ).strip()

        match = re.search(r"\(([^()]*)\)(\S*)$", text)
        if match is None:
            return clean(text)
        body = clean(match.group(1))
        head = text[: match.start()].rstrip()
        return f"{head}({body}){match.group(2)}" if body else f"{head}{match.group(2)}"

    @staticmethod
    def _drop_target_cap(detail: str) -> str:
        """从限定串里去掉「最多N个目标」；别把「第2个起每目标×0.75」一起删了。"""

        parts = [part for part in detail.split(",") if not part.strip().startswith("最多")]
        return ",".join(part for part in parts if part.strip())

    def _sentence_damage(self, node: Mapping) -> str:
        """成句里的伤害写法：`300%攻击+210%神识的伤害`。

        完整说法「相当于…之和」在一条句子里出现五六次就压垮阅读，成句里用系数直写。
        """

        # 系数式伤害（`攻击系数`/`神识系数`）走现成写法：两段系数与两种资源一一对应，
        # 那里已经处理好了，重写只会丢信息。
        if "攻击系数" in node or "神识系数" in node:
            effect = self._damage_fields(node)
            detail = effect.details_text()
            # 目标已写成「至多N名」时，details 里的「最多N个目标」是同一条信息的第二次。
            if int(node.get("最多目标", 0) or 0):
                detail = self._drop_target_cap(detail)
            body = effect.body()
            return f"{body}({detail})" if detail else body
        value = node.get("数值")
        if isinstance(value, Mapping) and value.get("能力") == "计算数值":
            pieces = []
            for side in ("左值", "右值"):
                read = value.get(side)
                if not isinstance(read, Mapping):
                    continue
                percent = read.get("百分比")
                if percent is None:
                    continue
                pieces.append(f"{_format_number(percent)}%{read.get('属性') or ''}")
            body = "+".join(pieces) if pieces else self._value(value)
        else:
            body = f"{_format_number(value) if isinstance(value, (int, float)) else self._value(value)}点"
        resource = str(node.get("资源") or "")
        if resource == "血气":
            resource = ""
        form = str(node.get("伤害形式") or "")
        detail = self._damage_fields(node).details_text()
        # 目标已经写成「至多N名」时，details 里的「最多N个目标」是同一条信息的第二次。
        if int(node.get("最多目标", 0) or 0):
            detail = self._drop_target_cap(detail)
        text = f"{body}的{resource}{form}伤害"
        return f"{text}({detail})" if detail else text

    def _sentence_condition(self, cond: object) -> str:
        """条件进句子：战斗记录的 0/1 读「有/无」，其余走现成条件渲染。"""

        if not isinstance(cond, Mapping):
            return ""
        if cond.get("能力") == "数值条件":
            left = cond.get("左值")
            if isinstance(left, Mapping) and left.get("来源") == "战斗记录":
                name = self._strip_card_prefix(str(left.get("名称") or ""))
                if name:
                    right = cond.get("右值")
                    if right == 1:
                        return f"有[{name}]"
                    if right == 0:
                        return f"无[{name}]"
                    return f"[{name}]为{_format_number(right)}"
        # 状态条件 / 标签条件 / 类型条件 等：用现成渲染，多行或不成立就放弃。
        text = self._condition(cond)
        if not text or "\n" in text or "●" in text:
            return ""
        return text.strip()

    def _ability_iterate_targets(self, node: Mapping) -> str:
        # 挤在一行里的遍历（嵌在重复/尝试/事务里）也要能读「第N名」。
        with self._rank_scope(node):
            sentence = self._iterate_sentence(node)
            if sentence:
                return sentence
            body = self._block(node.get("效果"))
        return f"对{self ._target (node .get ('目标'))}逐个执行:{body}"

    def _ability_repeat(self, node: Mapping) -> str:
        times = self._value(node.get("次数"))
        head = f"至多重复{times }次" if node.get("失败时停止") else f"重复{times }次"
        # 冒号接一整个效果块，读着像在列清单；这里是一件动作，用逗号连。
        return f"{head},{self ._block (node .get ('效果'))}"

    def _ability_attempt(self, node: Mapping) -> str:
        trial = self._block(node.get("尝试效果"))
        success = node.get("成功效果")
        failure = node.get("失败效果")
        # 成功与失败分支同内容是引擎里**唯一**能表达「尝试之后无论如何都做某件事」的
        # 写法：`_run_effects` 短路返回，把它写进同一个效果数组，尝试失败时就会被跳过。
        # 文本上收成一句，别让玩家读到两个一模一样的句子。
        if failure is not None and _fingerprint(success) == _fingerprint(failure):
            return f"{trial };然后无论成败,{self ._block (success )}"
        text = f"{trial };若能则{self ._block (success )}"
        if failure is not None:
            text += f";若不能则{self ._block (failure )}"
        return text

    def _ability_transaction(self, node: Mapping) -> str:
        text = f"一并{self ._block (node .get ('效果'))}"
        if node.get("失败效果"):
            text += f";若不成立则{self ._block (node ['失败效果'])}"
        return text

    def _ability_listen_event(self, _node: Mapping) -> str:
        """被动槽位里的监听应当由 `_passive` 处理；走到这里说明嵌套位置不对。"""

        return self._flag("监听事件", "出现在非被动槽位")

        # —— 公共片段 ——————————————————————————————————————————————

    def _short_fall(self, node: Mapping) -> str:
        return _shortfall_text(node.get("不足时是否失败"))


_ASCII_PUNCT = str.maketrans({
    "：": ":", "，": ",", "。": ".", "；": ";",
    "（": "(", "）": ")", "！": "!", "？": "?",
    "–": "-", "—": "-", "−": "-",
    "、": ",", "「": "[", "」": "]", "【": "[", "】": "]",
    "•": "·", "　": "  ",
})


def player_text_punctuation(text: object) -> str:
    return str(text).translate(_ASCII_PUNCT)


def _card_effect_lines(effect: EffectDisplay) -> list[str]:
    text = _effect_text(effect)
    if not text:
        return []
    prefix = ""
    if not isinstance(effect, (str, EffectHeading)) and effect.bullet_prefix:
        prefix = f"·{effect.bullet_prefix}"
    return [prefix + line for line in text.splitlines() if line.strip()]


def _card_skill_lines(skill: SkillDisplay) -> list[str]:
    parts = []
    if skill.energy is not None:
        if skill.target_count:
            # 「耗神12(基础耗神8,每个目标+2)」外面那个 12 是算出来的结果，
            # 括号里已经把构成说全了，玩家自己加比读两个数快。只留构成。
            parts.append(
                f"基础耗神{_format_number(skill.base_energy)}"
                f",每个目标+{_format_number(skill.per_target_energy)}"
            )
        else:
            parts.append(f"耗神{_format_number(skill.energy)}")
    if skill.cooldown is not None:
        parts.append(f"冷却{skill.cooldown}回合")
    # 卡名已经在上面那行写着，这里只说「第几条、什么类型」，不再重复名字。
    # 极版把类型词写成「极主动」，不再额外多一句解释。
    head = f"{skill.ordinal}{'极' if skill.extreme else ''}主动"
    if parts:
        head += ":" + ",".join(parts) + "."
    lines = [head]
    if skill.maximum_uses is not None:
        lines.append(f"整场最多施展{skill.maximum_uses}次.")
    for cost in skill.costs:
        text = _effect_text(cost)
        if text:
            lines.append(f"发动:{text}")
    if skill.sentence:
        # 成句按中文句号断行：一段到底在 QQ 里滚屏难读，一句一行还能扫。
        # 用 `。` 而不是 `.` 分割——半角点会切断小数（`0.55` → `0.` + `55`）。
        lines.extend(
            player_text_punctuation(part.strip()) + "." for part in skill.sentence.split("。") if part.strip()
        )
    else:
        for effect in skill.effects:
            rendered = _card_effect_lines(effect)
            # 可叠层的状态一律标层数，1 层也标：旁边有 ×2 时，不标的那个看着像漏了。
            # 层数来自 `状态.层数`（`_add_status_fields` 读入 `stacks`），不再靠重复折叠。
            # 控制类没有层数上限，不在此列。
            stackable = isinstance(effect, AddStatusEffect) and bool(effect.stack_limit)
            if stackable:
                rendered = [line + f"×{effect.stacks}" for line in rendered]
            lines.extend(rendered)
    return _wrap_long_lines(lines)


#: 单行字数上限。手机一屏约 18-20 个汉字宽，「成句」一条动不动 80-100 字，
#: 在 QQ 里要横滚或折行折得难看。超过这个长度就在逗号/分号处软换行。
LINE_LIMIT = 56


def _wrap_long_lines(lines: list[str]) -> list[str]:
    """把过长的句子在逗号处断开，续行缩进两格。不动语义，只动排版。"""

    wrapped: list[str] = []
    for line in lines:
        text = line.rstrip()
        if len(text) <= LINE_LIMIT:
            wrapped.append(line)
            continue
        # 只在括号外的逗号/分号处断：括号里是限定语，拆开就读不懂了。
        depth = 0
        cuts: list[int] = []
        for index, char in enumerate(text):
            if char == "(":
                depth += 1
            elif char == ")":
                depth = max(0, depth - 1)
            elif char in ",;" and depth == 0:
                cuts.append(index + 1)
        if not cuts:
            wrapped.append(line)
            continue
        current = ""
        start = 0
        for cut in [*cuts, len(text)]:
            piece = text[start:cut]
            if current and len(current) + len(piece) > LINE_LIMIT:
                # 续行不缩进：缩进让同一张卡的行首参差不齐，玩家会以为缩进有意义。
                wrapped.append(current.rstrip())
                current = piece.lstrip()
            else:
                current += piece
            start = cut
        if current.strip():
            wrapped.append(current.rstrip())
    return wrapped


def _is_stackable(node: Mapping) -> bool:
    """这个 `添加状态` 是不是在放可叠层的东西。"""

    holder = node.get("状态")
    if not isinstance(holder, Mapping):
        return False
    return holder.get("层数上限") is not None


def _is_self_target(target: object) -> bool:
    """目标是「自身」吗。自身 = 施法者自己，不是「前面那个目标对象」。

    「并对其」的「其」指代上一条效果选中的对象；「对自身施加」里的「自身」是
    固定指施法者，不能被缩写成「并对其」（那会让玩家以为状态加给了上一个敌人）。
    """

    if isinstance(target, str):
        return target == "自身"
    if isinstance(target, Mapping):
        return target.get("范围") == "自身"
    # 渲染后的 TargetSelection 对象（`card_display.py`）只有 `scope` 属性；
    # 用 duck-typing 读，避免跨模块导入。
    return getattr(target, "scope", None) == "自身"


def _without_name(node: object) -> object:
    """比较两条效果是否同内容时忽略 `名称`。

    `星屑·起/承/转/合` 这类分段名是内部账本，卡面不显示；效果一样就该合并成
    「连续4次」，否则四行一字不差，读者会当成复制粘贴事故。
    """

    if isinstance(node, Mapping):
        return {key: value for key, value in node.items() if key != "名称"}
    return node


def _merge_threshold_cross(conditions: list[str]) -> list[str]:
    """把「受伤前≥阈值 + 当前<阈值」合成「降低至阈值以下」。

    「降低至」这个动词本身已经包含「之前在上、之后在下」，用它替掉两条静态条件：

      受伤前血气达到上限×35% 且 自身当前血气小于上限×35%
      → 自身血气降低至35%以下
    """

    if len(conditions) < 2:
        return conditions
    low = re.compile(r"自身当前(血气|神魂|精神|护盾)小于自身的\1上限×(\d+(?:\.\d+)?)%")
    was_high = re.compile(r"受伤前(血气|神魂|精神|护盾)达到自身的\1上限×(\d+(?:\.\d+)?)%")
    result: list[str] = []
    consumed: set[int] = set()
    for index, text in enumerate(conditions):
        if index in consumed:
            continue
        match = low.search(text)
        if match:
            attr, percent = match.group(1), match.group(2)
            for other, candidate in enumerate(conditions):
                if other == index or other in consumed:
                    continue
                if was_high.search(candidate) and f"{attr}上限×{percent}%" in candidate:
                    consumed.add(other)
                    # 「跌破」本身就含「之前在上、现在在下」，比「降低至…以下」短且准。
                    result.append(f"自身{attr}跌破{percent}%")
                    break
            else:
                result.append(text)
            continue
        result.append(text)
    return result


def _strip_leading_condition(body: str) -> str:
    """去掉「若…,则…」的外壳，只留「则」后面的动作。"""

    match = re.match(r"^若[^,]*,(则|,)(.+)$", body)
    if match is None:
        return body
    inner = match.group(2).strip()
    # `(a;然后 b)` 这类整段括号也拆开
    if inner.startswith("(") and inner.endswith(")"):
        inner = inner[1:-1]
    return inner.replace(";然后", ",").strip()


def _attach_repeat(text: str, repeat: int) -> str:
    """把层数挂到方括号状态名后面：`施加[蛊虫]×2(…)`。"""

    match = re.search(r"\[[^\]]+\]", text)
    if match is None:
        return f"{text}×{repeat}"
    end = match.end()
    return f"{text[:end]}×{repeat}{text[end:]}"


#: 事件当事人里**没有**承受位的事件：`_event_parties` 的「承受者」取事件目标，而这几种
#: 事件的目标位是空的（或根本不是「挨打的那个人」）。`承受者` 视角碰上它们时不能机械改
#: 被动式，否则会读出「自身被行动开始」这种句子（`玩家语言映射.md` A1 的边界条款）。
NO_RECEIVER_EVENTS = frozenset({
    BATTLE_START, BATTLEFIELD_FORMED, ACTION_START, ACTION_END, ACTION_DECISION_BEFORE,
    DEATH_AFTER, KILL_AFTER, FORMATION_ROTATED,
})

#: 「承受者」视角的被动式措辞。只有事件里确有承受位、且原短语是主动式时才换词。
PASSIVE_EVENT_PHRASES = {
    DAMAGE_BEFORE: "受到伤害前",
    DAMAGE_AFTER: "受到伤害后",
    RECOVER_BEFORE: "被恢复前",
    RECOVER_AFTER: "被恢复后",
}

#: 需要点明「该次事件是它推出去的」的事件。其余事件（`行动开始`…）本身说的就是行动者
#: 自己的动作，再加「出手」会变成「自身出手行动开始时」。
ACTOR_DAMAGE_EVENTS = frozenset({DAMAGE_BEFORE, DAMAGE_AFTER})


def _passive_phrase(phrase: str) -> str:
    """主动式事件短语改被动位；没登记的原样返回。"""

    mapped = PASSIVE_EVENT_PHRASES.get(phrase)
    if mapped is not None:
        return mapped
    return phrase.replace("造成", "受到")


def _listener_trigger(listener: ListenerDisplay) -> str:
    """触发主句「每当〈谁〉〈时点〉」，`玩家语言映射.md` A 组的唯一实现。

    主语由「观察角色 × 阵营关系」译出。观察角色是事件当事人的位次，**不是措辞**：
    数据里 `观察角色=承受者` + `事件=造成伤害前` 说的是「自身**即将受到**伤害前」，
    原来无条件写「自身」，等于把防反卡渲染成输出前置——玩家会把整张卡用错方向。
    """

    camp = "任意角色" if listener.camp == "任意" else listener.camp
    event = listener.event
    if listener.observer == "承受者":
        if listener.event_key in NO_RECEIVER_EVENTS:
            # 没有承受位：「每有角色死亡后」，不是「每当自身死亡后」。
            return f"每有角色{event}" if not camp else f"每当{camp}{event}"
        return f"每当{camp or '自身'}{_passive_phrase(event)}"
    if listener.observer == "行动者" and listener.event_key in ACTOR_DAMAGE_EVENTS:
        # 「自身出手造成伤害前」——「出手」是唯一能区分「我推出去的」和「打在我身上」的字。
        return f"每当{camp}行动{event}" if camp else f"每当自身出手{event}"
    # 来源（以及阵营已写明的任意己方 / 任意敌方）：阵营作主语，没有阵营就是持有者自己。
    return f"每当{camp}{event}" if camp else f"每当自身{event}"


def _card_listener_lines(listener: ListenerDisplay, *, show_observer: bool = False) -> list[str]:
    # 观察角色现在**无条件**参与生成（见 `_listener_trigger`）。`show_observer` 是旧签名
    # 留下来的开关，保留只为调用方不改：方向写错不是「显示不开」的问题，是语义反了。
    del show_observer
    head = _listener_trigger(listener)
    # 条件与次数本来各带一个括号，输出成「(带[X]标签)(整场最多1次)」两个括号连排；
    # 合成一个括号，用逗号分隔——主句只剩「谁·何时」，限定都退到括号里。
    conditions = [condition if isinstance(condition, str) else condition.text()
                  for condition in listener.conditions]
    conditions = _merge_threshold_cross(conditions)
    limits: list[str] = []
    for kind, count in listener.limits:
        if kind == "同一连锁" and count == 0:
            limits.append("同一连锁不限次数")
        elif kind == "整场":
            # 「整场1次」缩成标签，读不出能不能再来一次。监听走的是「触发」，
            # 主动技能那边说的是「施展」，两个词别混。
            limits.append(f"整场只触发{count}次")
        else:
            # 「限1次」看不出是整场、每回合还是每次行动——三种读法差一个数量级
            # （陨落心炎打 8 个人，每次行动 1 次和每目标 1 次相差 8 倍）。
            limits.append(f"{kind}最多{count}次")
    # 「被移除状态后」+「状态等于火种」= 「火种被移除后」。前者是引擎的时机词，
    # 后者是这次具体的状态，合并成一句玩家才读得懂。
    if listener.event_key == STATUS_REMOVED:
        merged = [c for c in conditions if not c.startswith("状态等于")]
        names = [c[len("状态等于"):].strip() for c in conditions if c.startswith("状态等于")]
        if merged is None:
            merged = []
        if names:
            head = head.replace("被移除状态后", f"[{names[0]}]被移除后")
            conditions = merged
            conditions = _merge_threshold_cross(conditions)
    tail = "且".join(conditions)
    if limits:
        tail = f"{tail},{','.join(limits)}" if tail else ",".join(limits)
    if tail:
        head += f"({tail})"
    # 所有效果都能压成短语时，整条监听写成一句：条件在前，动作依次用逗号连。
    # 「依次执行:」+ 缩进列表只在有压不了的结构（嵌套分支、循环）时才用。
    parts: list[str] = []
    for effect in listener.effects:
        piece = _effect_text(effect)
        if not piece or "\n" in piece or "●" in piece:
            parts = []
            break
        text = piece.strip()
        # 可叠层状态一律标层数，1 层也标——旁边有 ×2 时，不标的那个看着像漏了。
        if isinstance(effect, AddStatusEffect) and effect.stack_limit:
            text = text.replace(f"[{effect.name}]", f"[{effect.name}]×1", 1)
        # 同一条监听里的多个效果：目标一样写「并对其」，换了对象写「同时」。
        # 「自身」不参与（见 _require_sequence 同款注释）。
        target = getattr(effect, "target", None)
        if parts and not _is_self_target(target):
            previous = getattr(listener.effects[listener.effects.index(effect) - 1], "target", None)
            if target is not None and target == previous:
                text = re.sub(
                    r"^对[^,造成的施加恢复消耗移除]{1,12}(?=造成|施加|恢复|消耗|移除)",
                    "并对其", text, count=1,
                )
            else:
                text = re.sub(r"^对(?!其)", "同时对", text, count=1)
        parts.append(text)
    if parts:
        # 必须返回 wrap 的全部行——只取 [0] 会把换行后的后半句整段丢掉。
        return _wrap_long_lines([f"{head},{','.join(parts)}"])
    head += ",依次执行:"
    lines = [head]
    for effect in listener.effects:
        lines.extend(_card_effect_lines(effect))
    return lines


def _card_standing_lines(ability: StandingAbilityDisplay) -> list[str]:
    fields = ability.fields
    kind = ability.kind
    if kind in {"属性转化", "属性溢出转化"}:
        extra = "超出最高有效值的部分" if kind == "属性溢出转化" else ""
        ratio = _format_number(round(float(fields.get("转化比例", 1.0)) * 100, 10))
        return [f"{fields.get('来源属性', '')}{extra}按{ratio}%转成{fields.get('目标属性', '')}."]
    if kind == "固定增伤":
        damage = ability.fixed_damage
        multiplier = damage.multiplier if damage is not None else fields.get("伤害倍率", "")
        gain = f"伤害 ×{_format_number(multiplier)}"
        condition = damage.condition if damage is not None else None
        # 条件是「什么情况下才生效」，不是和效果并列的事实——放前面说成「XX时」，
        # 写成 `伤害 ×1.3 · 目标等级高于自身` 会被读成「伤害×1.3，且对方等级更高」。
        limits: list[str] = []
        if condition is not None:
            if condition.gender:
                limits.append(f"目标性别为{condition.gender}")
            if condition.status:
                limits.append(f"目标带{condition.status}")
            if condition.status_category:
                limits.append(f"目标带{condition.status_category}状态")
            if condition.has_shield is True:
                limits.append("目标有护盾")
            if condition.has_shield is False:
                limits.append("目标无护盾")
            if condition.health_ratio_at_most is not None:
                limits.append(f"目标血气不高于{_format_number(condition.health_ratio_at_most * 100)}%")
            if condition.health_ratio_at_least is not None:
                limits.append(f"目标血气不低于{_format_number(condition.health_ratio_at_least * 100)}%")
            if condition.level_above_source:
                limits.append("目标等级高于自身")
        return [f"{'且'.join(limits)}时,{gain}" if limits else gain]
    if kind == "固定破盾":
        return ["造成的伤害无视护盾."]
    if kind == "百分比加成":
        return [_percentage_bonus_text(fields.get("属性", ""), fields.get("百分比")) + "."]
    if kind == "固定目标优先":
        # 后半句「多件同装按最前孔位 / 技能效果指定时按其规则」是实现细节：
        # 玩家既不知道「孔位」是什么，也不需要知道，写在卡面只添乱。
        return [f"默认行动目标按{fields['排序']}选择."]
    if kind == "固定属性加成":
        rows = [
            f"{'降低' if number < 0 else '提升'}{_format_number(abs(number))}{'%' if percent else ''}{name}"
            for name, number, percent in fields.get("条目", ())
        ]
        # 常驻是这张卡的第三个效果，跟主动、应对一样要占序号。
        # 「常驻:」这个前缀由渲染方连同序号一起给，这里只交出属性变化本身。
        return [",".join(rows)] if rows else []
    return [f"〈未支持:{kind}〉"]


def card_lines(
    sections: Mapping[str, CardSection], *, show_observer: bool = False,
) -> list[str]:
    """把卡面栏目渲染成最终文本行；聊天与网页共用这一份措辞。"""

    lines: list[str] = []
    for _kind, rows in sections.items():
        if not rows:
            continue
        for row in rows:
            if isinstance(row, SkillDisplay):
                lines.extend(_card_skill_lines(row))
            elif isinstance(row, PassiveSkillDisplay):
                # 类型由条目自己说：应对和应式入链方式不同，不能都叫应对。
                # 极版把类型词写成「极应对/极应式」。
                # 这是条目标签不是句子，结尾不加句号——用冒号把下面的正文接起来。
                label = f"{'极' if row.extreme else ''}{row.label}"
                parts = []
                if row.energy is not None:
                    parts.append(f"耗神{_format_number(row.energy)}")
                if row.cooldown is not None:
                    parts.append(f"冷却{row.cooldown}回合")
                head = f"{row.ordinal}{label}"
                if parts:
                    head += ":" + ",".join(parts) + "."
                lines.append(head)
                for listener in row.listeners:
                    lines.extend(_card_listener_lines(listener, show_observer=show_observer))
            else:
                for line in _card_standing_lines(row):
                    lines.append(f"{row.ordinal}常驻:{line}")

    # 正文行末统一补句号；被排版断开的续行本来就没有句号，
    # 补上正好把「这句还没说完」变成「这是完整的一行」。
    finished = []
    for line in lines:
        text = line.rstrip()
        # 逗号结尾说明动作被断到下一行了，句号补在整句收尾处，不在这里。
        if not text or text.endswith((".", ",", ":", "。", "，", "：")):
            finished.append(text)
        else:
            finished.append(text + ".")
    return [player_text_punctuation(line) for line in finished]


def effect_lines(effects: Sequence[EffectDisplay]) -> list[str]:
    """把效果序列渲染成最终文本行；查看页的丹药与环境共用。"""

    lines: list[str] = []
    for effect in effects:
        lines.extend(_card_effect_lines(effect))
    return [player_text_punctuation(line) for line in lines]


def listener_lines(
    listeners: Sequence[ListenerDisplay], *, show_observer: bool = False,
) -> list[str]:
    """把监听序列渲染成最终文本行；查看页的丹药与环境共用。"""

    lines: list[str] = []
    for listener in listeners:
        lines.extend(_card_listener_lines(listener, show_observer=show_observer))
    return [player_text_punctuation(line) for line in lines]


def card_display_sections(
    entity: Mapping[str, object], controls: Mapping | None = None,
) -> dict[str, CardSection]:
    """返回查看页的能力栏目，主动和应对保留技能字段。"""
    sections = CardText(entity, controls).display_sections()
    return {
        kind: rows if kind in {"主动", "应对", "应式", "常驻"}
        else tuple(player_text_punctuation(line).rstrip(";") for line in rows)
        for kind, rows in sections.items()
    }


def standing_ability_lines(
    abilities: Sequence[Mapping[str, object]], controls: Mapping | None = None,
) -> tuple[str, ...]:
    """装配能力（固定属性加成 / 百分比加成 / 固定增伤 …）→ 中文句子。

    这是「装配能力翻译」的唯一入口：功法、器律走 `display_sections`，血脉等
    「能力数组不在 `效果` 字段里」的来源走这里，共用同一套措辞，不在调用方再
    手写一份翻译。只认装配类能力（`_card_standing_lines` 能译的），其余能力忽略。
    """

    renderer = CardText({"效果": list(abilities)}, controls)
    sections = renderer.display_sections()
    standing = sections.get("常驻", ())
    lines: list[str] = []
    for row in standing:
        lines.extend(_card_standing_lines(row))
    return tuple(player_text_punctuation(line).rstrip(";") for line in lines)


def card_line(text: str) -> str:
    return player_text_punctuation(text).rstrip(";")


def environment_effects(
    stage: Mapping[str, object], controls: Mapping | None = None,
) -> tuple[tuple[EffectDisplay, ...], tuple[ListenerDisplay, ...]]:
    """保留入阶能力的顺序与常驻监听边界，复用卡面的递归能力解释。"""
    renderer = CardText(stage, controls)
    entry: list[EffectDisplay] = []
    for node in stage["入阶能力"]:
        effect = renderer._effect_display(node)
        if effect:
            entry.append(player_text_punctuation(effect) if isinstance(effect, str) else effect)
    return tuple(entry), tuple(_listener_display(renderer, node) for node in stage["常驻能力"])


def _listener_display(renderer: CardText, node: Mapping) -> ListenerDisplay:
    camp, event = renderer._trigger_subject(node)
    conditions = node.get("条件")
    if not conditions:
        fragments = ()
    elif not isinstance(conditions, Sequence) or isinstance(conditions, (str, bytes)):
        fragments = (renderer._conditions(conditions),)
    else:
        fragments = tuple(renderer._listener_condition(condition) for condition in conditions)
    return ListenerDisplay(
        str(node.get("观察角色") or "来源"),
        camp, event, fragments,
        renderer._listener_limits(node),
        tuple(renderer._require_sequence(node.get("效果"))),
        str(node.get("事件") or ""),
    )


def listener_display(
    holder: Mapping[str, object], controls: Mapping | None = None,
) -> tuple[ListenerDisplay, ...]:
    """解释状态承载的监听，保留触发条件与效果的边界。"""
    renderer = CardText(holder, controls)
    return tuple(_listener_display(renderer, node) for node in holder.get("监听") or ())


def weapon_text_lines(
    entity: Mapping[str, object],
    attributes: Mapping | None = None,
    controls: Mapping | None = None,
) -> dict[str, object]:
    """武器查看文本：攻魂系数、常驻效果、兵势三块，全部由战斗核心出。

    攻魂系数与常驻效果是「字段名 → 数值」的直译，单位由属性定义决定；
    兵势是能力翻译，按「变化 / 档位 / 质变」拆开。武器文本不再经过
    `item_catalog` 的兵势解析层，这里就是唯一出口。
    """

    coefficients = entity.get("攻魂系数") or {}
    stats = entity.get("效果") or {}
    return {
        "攻魂系数": " / ".join(
            f"{name} {_weapon_number(value)}"
            for name, value in coefficients.items()
        ) if isinstance(coefficients, Mapping) else "",
        "常驻": tuple(
            (str(name), _weapon_number(value), _weapon_unit(name, attributes))
            for name, value in stats.items()
        ) if isinstance(stats, Mapping) else (),
        "兵势": _weapon_momentum_sections(entity, controls),
    }


def _weapon_number(value: object) -> str:
    """武器数值转文本：整数不写小数点，小数按数据精度。"""

    number = float(value)
    if number == int(number):
        return str(int(number))
    return f"{number:.2f}".rstrip("0").rstrip(".")


def _weapon_unit(name: object, attributes: Mapping | None) -> str:
    """属性单位由定义决定：`显示=百分比` 或 `单位=%` 补 `%`，其余不补。"""

    if not attributes:
        return ""
    definition = attributes.get(str(name))
    if not isinstance(definition, Mapping):
        return ""
    if str(definition.get("显示") or "") == "百分比" or str(definition.get("单位") or "") == "%":
        return "%"
    return ""


def _momentum_delta(
    child: Mapping, renderer: "CardText",
) -> str:
    """变化行里「修改构筑计量」的简洁文本：只给方向 + 数值，不带计量名。

    兵势栏目标题「兵势:」已定上下文，`[兵势]` 是冗余；其余效果退回通用渲染。
    """

    if child.get("能力") == "修改构筑计量":
        mode = {"清空": "清零", "设置": "设为", "增加": "+"}.get(
            str(child.get("方式") or ""), "−"
        )
        value = "" if mode == "清零" else _format_number(child.get("数值"))
        return player_text_punctuation(f"{mode}{value}")
    return player_text_punctuation(renderer._effect(child))


def _weapon_momentum_sections(
    entity: Mapping[str, object], controls: Mapping | None = None,
) -> dict[str, object]:
    """兵势段：计量 / 上限 + 变化、效果两组文本行。

    变化行是兵势层数的涨落（含掉层），只给方向 + 数值（`+3`/`-1`），
    计量名不重复——栏目标题「兵势:」已定上下文；效果行是各阶
    `百分比派生` 收益，带 `1.`/`2.`… 序号，按档位阈值升序。
    带条件的泄势监听（如「技能冷却完成时 -5 兵势 + 行动条」）按其档位
    阈值并进对应阶的效果行，不单列。全英文半角标点。
    """

    momentum = entity.get("兵势")
    if not isinstance(momentum, Mapping) or not momentum:
        return {}
    renderer = CardText({"监听": momentum.get("能力") or ()}, controls)
    changes: list[str] = []
    tiers: dict[int, str] = {}
    for node in momentum.get("能力") or ():
        if not isinstance(node, Mapping):
            continue
        effects = node.get("效果")
        if not isinstance(effects, Sequence) or isinstance(effects, (str, bytes)):
            continue
        if not effects:
            continue
        derived = [
            child for child in effects
            if isinstance(child, Mapping) and child.get("能力") == "百分比派生"
        ]
        tier = int(_momentum_threshold(node))
        event = renderer._trigger_subject(node)[1]
        text = ", ".join(player_text_punctuation(renderer._effect(child)) for child in effects)
        if tier > 0 and derived:
            # 带档号的收益：这一阶的百分比派生。
            tiers[tier] = text
            continue
        if tier > 0 and (node.get("条件") or len(effects) > 1):
            # 带档号的泄势类（带条件 / 多效果）：并进同阶效果行，接在派生收益之后。
            suffix = f", {event}, {text}" if event else f", {text}"
            tiers[tier] = (tiers.get(tier, "") + suffix).strip(", ")
            continue
        # 无档号或纯涨层：归变化行，不带序号。只给方向 + 数值，计量名不重复。
        delta = ", ".join(_momentum_delta(child, renderer) for child in effects)
        changes.append(f"[{event}] {delta}" if event else delta)
    decay = int(momentum.get("掉层") or 0)
    if decay:
        changes.append(f"[行动开始时] -{decay}")
    # 序号用圈码（`_ordinal`），档位阈值即序号。
    ordered = [
        f"{_ordinal(tier)} {text}"
        for tier, text in sorted(tiers.items())
    ]
    return {
        "计量": str(momentum.get("计量") or ""),
        "上限": int(momentum.get("上限") or 0),
        "变化": tuple(changes),
        "效果": tuple(ordered),
    }


def _momentum_threshold(node: Mapping) -> float:
    """监听条件里「兵势档 ≥ N」的 N；取不到返回 0（调用方归入变化行，不进档位序号）。"""

    conditions = node.get("条件")
    if not isinstance(conditions, Sequence) or isinstance(conditions, (str, bytes)):
        return 0.0
    for condition in conditions:
        if not isinstance(condition, Mapping):
            continue
        if condition.get("能力") != "数值条件":
            continue
        left = condition.get("左值")
        if not isinstance(left, Mapping):
            continue
        if str(left.get("来源") or "") != "构筑计量":
            continue
        if str(condition.get("比较") or "") not in ("大于等于", "大于"):
            continue
        return float(condition.get("右值") or 0)
    return 0.0


def environment_view(
    stage: Mapping[str, object], controls: Mapping | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """战场环境一阶的查看文本：入阶效果行、常驻监听行。

    「查看」只关心这两个最终文本列，不再自己拆 `environment_effects`
    再逐段 `effect_lines` / `listener_lines`——这段组装收口到战斗核心。
    """

    entry, listeners = environment_effects(stage, controls)
    return tuple(effect_lines(entry)), tuple(listener_lines(listeners))


def medicine_listener_text(
    effect: Mapping[str, object], controls: Mapping | None = None,
) -> tuple[str, ...]:
    """丹药效果承载的监听文本行（带观察者），查看页专用。

    「查看」把丹药「效果」里的监听解释成文本，只调这一个口，不自己
    拼 `listener_display` + `listener_lines(show_observer=True)`。
    """

    return tuple(listener_lines(listener_display(effect, controls), show_observer=True))


def card_view_text(
    entity: Mapping[str, object], controls: Mapping | None = None,
) -> tuple[str, ...]:
    """构筑卡面的查看文本行（带观察者），查看页专用。

    「查看」的卡面正文与「装配预览」不同：这里要 `show_observer=True`，
    且不保留栏目结构、直接给最终文本行。组装收口到战斗核心。
    """

    return tuple(card_lines(card_display_sections(entity, controls), show_observer=True))


def listener_summary(
    node: Mapping[str, object], controls: Mapping | None = None,
) -> str:
    """一个监听节点「发动时做了什么」的单行摘要，供战报「应对发动后」附句。

    复用 `_skill_summary` 的取舍：只挑有实际结果的效果（伤害、恢复、施加状态），
    没有才退回第一条，避免把「[护体已用]设为1」这类记账当成效力说明。跨卡查不到
    就留空，不编。战报只用来补「XX发动[卡名],做了什么」的后半句，不是卡面正文，
    所以只要第一句、不排分条、不带项目符号。
    """

    renderer = CardText(node, controls)
    effects = node.get("效果")
    if isinstance(effects, Mapping):
        effects = [effects]
    rows = [effect for effect in (effects or ()) if isinstance(effect, Mapping)]
    # 记账型能力不产生可见结果，摘它们等于没摘。
    bookkeeping = {"记录战斗事实", "修改构筑计量", "触发技能"}
    ordered = [effect for effect in rows if effect.get("能力") not in bookkeeping] + rows
    for effect in ordered:
        display = renderer._effect_display(effect)
        text = display.text() if not isinstance(display, str) else display
        text = text.strip().lstrip("•").strip().rstrip(";").strip()
        if text:
            return text.splitlines()[0]
    return ""


#: 通用数值键：这些键无论挂在哪个能力下，都随品级「能力倍率」缩放展示值。
_SCALE_KEYS = frozenset(
    {
        "数值",
        "属性",
        "永久属性",
        "品级倍率",
        "恢复百分比",
        "保留血气",
        "保留神魂",
        "护盾比例",
        "治疗比例",
    }
)
#: 伤害系数字段：只应在「造成伤害/双资源伤害/追加攻击」能力下缩放。
#: 战斗侧这些系数随 `品级倍率` 放大，文案必须如实同步，否则圣品显示仍是黄品值。
_DAMAGE_COEFFICIENT_KEYS = frozenset({"攻击系数", "神识系数"})


def scale_display_fields(
    fields: Mapping[str, object], multiplier: float,
) -> dict[str, object]:
    """按能力上下文放大展示用数值——品级「能力倍率」对全部效果统一缩放。

    这是展示侧的唯一缩放入口：`查看物品`、`装配台` 都从这里取缩放后的字段再渲染，
    不得各自复刻一套「哪些能力、哪些字段该缩放」的判定。

    - 通用数值键（`数值`/`属性`/…）照常缩放；
    - 伤害系数（`攻击系数`/`神识系数`）在造成伤害类能力下缩放；
    - 状态「效果」（添加状态）、形态「属性变化」（切换形态）同样缩放。
    """

    value = plain(fields)
    assert isinstance(value, dict)
    _scale_display_node(value, multiplier)
    return value


def _scale_display_node(value: object, multiplier: float, ability: str = "") -> None:
    if isinstance(value, dict):
        # 效果能力节点：锁定当前能力上下文。
        node_ability = value.get("能力")
        current_ability = str(node_ability) if isinstance(node_ability, str) else ability
        for key, raw in list(value.items()):
            scaled = False
            if key in _SCALE_KEYS or (
                key in _DAMAGE_COEFFICIENT_KEYS
                and current_ability in {"造成伤害", "双资源伤害", "追加攻击"}
            ) or (
                key == "效果"
                and current_ability == "添加状态"
            ) or (
                key == "属性变化"
                and current_ability == "切换形态"
            ):
                if isinstance(raw, bool):
                    scaled = True
                elif isinstance(raw, (int, float)):
                    value[key] = round(float(raw) * multiplier, 4)
                    scaled = True
                elif isinstance(raw, dict):
                    for name, number in list(raw.items()):
                        if isinstance(number, (int, float)) and not isinstance(
                            number, bool
                        ):
                            raw[name] = round(float(number) * multiplier, 4)
                    scaled = True
                elif isinstance(raw, list):
                    value[key] = [
                        (
                            round(float(item) * multiplier, 4)
                            if isinstance(item, (int, float))
                            and not isinstance(item, bool)
                            else item
                        )
                        for item in raw
                    ]
                    scaled = True
            if not scaled:
                _scale_display_node(raw, multiplier, current_ability)
    elif isinstance(value, list):
        for raw in value:
            _scale_display_node(raw, multiplier, ability)


__all__ = [
    "CardText",
    "ListenerDisplay",
    "card_lines",
    "effect_lines",
    "listener_lines",
    "environment_effects",
    "listener_display",
    "card_display_sections",
    "standing_ability_lines",
    "weapon_text_lines",
    "environment_view",
    "medicine_listener_text",
    "card_view_text",
    "listener_summary",
    "scale_display_fields",
]
