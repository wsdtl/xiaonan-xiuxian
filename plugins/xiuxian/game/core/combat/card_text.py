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

import json
from dataclasses import dataclass, replace

from .display_text import event_phrase, is_base_attribute
from .fixed_rules import FixedDamageRule
from .mechanics import DEFAULT_TARGET_SCOPE

#: 取目标时的范围说法。
RANGE_PHRASES = {
    "自身": "自身",
    "当前目标": "当前目标",
    "效果来源": "效果来源",
    "事件来源": "事件来源",
    "事件承受者": "事件承受者",
    "行动者": "行动者",
    "己方": "己方",
    "敌方": "敌方",
    "全体": "全体",
    "任意": "任意角色",
    "关联对象": "关联对象",
    "主人": "主人",
    "控制者": "控制者",
    "本编组主战者": "本编组主战者",
}

#: 可以数人头的范围；只有这些范围才写「一名 / N名」。
COUNTABLE = frozenset({"己方", "敌方", "全体", "任意", "关联对象", "本编组主战者"})

#: 行动限制的玩家说法；引擎按这些键拦行动（见战斗核心的 _action_restricted）。
ACTION_LIMIT_PHRASES = {
    "行动": "行动",
    "技能": "使用技能",
    "普通攻击": "普通攻击",
    "使用丹药": "使用丹药",
}

SORT_PHRASES = {
    "默认": "",
    "随机": "随机",
    "血气比例从低到高": "血气比例最低",
    "血气比例从高到低": "血气比例最高",
    "速度从高到低": "速度最高",
    "行动条从高到低": "行动条最前",
}

#: 二元计算的写法；乘方与取小/取大另有句式，不走这张表。
CALC_PHRASES = {
    "相加": "+",
    "相减": "−",
    "相乘": "×",
    "相除": "÷",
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


def _join(items: Sequence[str], separator: str = ",") -> str:
    return separator.join(item for item in items if item)


def _plain(value: object) -> object:
    """把 mappingproxy 之类的只读容器摊成普通 dict/list。

    `ItemDetail.fields` 是 `MappingProxyType`，嵌套值也可能是只读视图，`json.dumps`
    直接吃会报 `Object of type mappingproxy is not JSON serializable`。
    """

    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [_plain(item) for item in value]
    return value


def _fingerprint(value: object) -> str:
    """比较两段能力树是否一模一样，用来识别「成败分支同内容」这种写法。"""

    return json.dumps(_plain(value), ensure_ascii=False, sort_keys=True)


def _is_nodes(value: object) -> bool:
    """判断一个字段是能力节点还是普通值。"""

    return isinstance(value, Mapping) and isinstance(value.get("能力"), str)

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


@dataclass(frozen=True)
class TargetSelection:
    scope: str
    single: bool
    count: str
    all_members: bool
    limit: str
    life: str
    exclude_self: bool
    identity: str
    status: str
    relation: str
    order: str

    def __str__(self) -> str:
        quantity = "一名" if self.single else f"{self.count}名" if self.count else ""
        base = f"{quantity}{self.scope}" + ("全体" if self.all_members else "")
        extras = _join([
            self.life, "不含自身" if self.exclude_self else "", self.identity,
            f"拥有[{self.status}]" if self.status else "",
            f"关联:{self.relation}" if self.relation else "", self.order,
            f"最多{self.limit}名" if self.limit else "",
        ])
        return base + (f"({extras})" if extras else "")


DisplayTarget = str | TargetSelection


@dataclass(frozen=True)
class SkillSelection:
    scope: str
    name: str
    order: str
    count: str
    all_members: bool

    def __str__(self) -> str:
        base = f"[{self.name}]" if self.scope == "指定技能" else self.scope
        if self.all_members:
            return base + "全体"
        order = {
            "随机": "随机一门",
            "冷却从低到高": "冷却最短的一门",
            "冷却从高到低": "冷却最长的一门",
            "释放顺序": "释放顺序最前的一门",
        }.get(self.order, "")
        return f"{order or (self.count + '门' if self.count else '')}{base}"


@dataclass(frozen=True)
class StatusSelection:
    owner: DisplayTarget
    name: str
    category: str
    order: str
    count: str
    all_members: bool

    def __str__(self) -> str:
        name = f"[{self.name}]" if self.name else ""
        category = f"{self.category}状态" if self.category else ""
        order = {"层数从高到低": "层数最多", "剩余行动从少到多": "剩余行动最少"}.get(self.order, "")
        quantity = "全部" if self.all_members else f"最多{self.count}个" if self.count else ""
        extras = _join([order, quantity])
        return f"{self.owner}的{name}{category}" + (f"({extras})" if extras else "")


DisplayReference = str | SkillSelection | StatusSelection


@dataclass(frozen=True)
class ActionGaugeEffect:
    target: DisplayTarget
    value: DisplayValue
    mode: str
    controlled: bool
    bullet_prefix: str | None = None

    def text(self) -> str:
        if self.mode == "增加":
            control = "(控制)" if self.controlled else ""
            return f"{self.target}行动延后{self.value}点{control}"
        if self.mode == "减少":
            return f"{self.target}行动提前{self.value}点"
        return f"将{self.target}的行动条设为{self.value}"


@dataclass(frozen=True)
class ResourceEffect:
    mode: str
    target: DisplayTarget
    resource: str
    value: DisplayValue
    limit: int
    falloff: str
    total_limit: str
    shortfall: bool | None
    bullet_prefix: str | None

    def text(self) -> str:
        if self.mode == "设置资源":
            return f"将{self.target}的{self.resource}设为{self.value}"
        if self.mode == "消耗资源":
            return f"{self.target}消耗{self.value}点{self.resource}" + _shortfall_text(self.shortfall)
        restrictions = []
        if self.limit:
            restrictions.append(f"最多{self.limit}个目标")
        if self.falloff:
            restrictions.append(f"第2个起每目标×{self.falloff}")
        if self.total_limit:
            restrictions.append(f"总量上限{self.total_limit}")
        suffix = f"({_join(restrictions)})" if restrictions else ""
        return f"{self.target}恢复{self.value}点{self.resource}{suffix}"


@dataclass(frozen=True)
class StatusAttributeChange:
    name: str
    magnitude: str
    decreasing: bool
    percent: bool

    def text(self) -> str:
        verb = "降低" if self.decreasing else "提升"
        unit = "%" if self.percent else ""
        return f"{verb}{self.magnitude}{unit}{self.name}"


@dataclass(frozen=True)
class AddStatusEffect:
    target: DisplayTarget
    name: str
    limit: int
    duration_unit: str
    duration: str
    duration_owner: str
    falloff: str
    controlled: bool
    control_description: str
    action_limits: tuple[str, ...]
    stack_limit: str
    attributes: tuple[StatusAttributeChange, ...]
    bullet_prefix: str | None

    def text(self) -> str:
        details = []
        if self.limit:
            details.append(f"最多{self.limit}个目标")
        if self.duration_unit:
            details.append(self.duration_unit)
        if self.duration:
            details.append(f"持续{self.duration}次{self.duration_owner}行动")
        if self.falloff:
            details.append(f"第2个起持续×{self.falloff}")
        if self.controlled:
            details.append("控制")
        if self.control_description:
            details.append(self.control_description)
        if self.action_limits:
            details.append("无法" + ",".join(self.action_limits))
        if self.stack_limit:
            details.append(f"最多{self.stack_limit}层")
        details.extend(attribute.text() for attribute in self.attributes)
        suffix = f"({_join(details)})" if details else ""
        return f"{self.target}获得[{self.name}]{suffix}"


@dataclass(frozen=True)
class DamageEffect:
    target: DisplayTarget
    value: DisplayValue
    form: str
    double: bool
    coefficients: bool
    attack: str
    soul: str
    ignore_defense: bool
    critical: bool
    blockable: bool
    unavoidable: bool
    limit: int
    falloff: str
    overflow: str
    bullet_prefix: str | None

    def text(self) -> str:
        if self.double:
            body = f"{self.value}点双资源伤害,同时削减气血与神魂"
        elif self.coefficients:
            parts = []
            if self.attack:
                parts.append(f"{self.attack}倍攻击的血气伤害")
            if self.soul:
                parts.append(f"{self.soul}倍神识的神魂伤害")
            body = "与".join(parts) or "0伤害"
        else:
            body = f"{self.value}的{self.form}伤害"
        details = [
            name for enabled, name in (
                (self.ignore_defense, "无视防御"), (self.critical, "可暴击"),
                (self.blockable, "可格挡"), (self.unavoidable, "不可闪避"),
            ) if enabled
        ]
        if self.limit:
            details.append(f"最多{self.limit}个目标")
        if self.falloff:
            details.append(f"第2个起每目标×{self.falloff}")
        if self.overflow:
            details.append(f"溢出{self.overflow}%给下一个目标")
        suffix = f"({_join(details)})" if details else ""
        return f"对{self.target}造成{body}{suffix}"


@dataclass(frozen=True)
class TriggerSkillEffect:
    target: DisplayTarget
    skill: DisplayReference
    ignore_cost: bool
    ignore_cooldown: bool
    bullet_prefix: str | None

    def text(self) -> str:
        marks = _join([
            text for enabled, text in (
                (self.ignore_cost, "不消耗精神"), (self.ignore_cooldown, "无视冷却"),
            ) if enabled
        ])
        suffix = f"({marks})" if marks else ""
        return f"令{self.target}施展{self.skill}{suffix}"


@dataclass(frozen=True)
class PayCostEffect:
    kind: str
    reference: DisplayReference
    amount: DisplayValue
    shortfall: bool | None
    bullet_prefix: str | None

    def text(self) -> str:
        match self.kind:
            case "资源":
                text = f"支付{self.amount}点{self.reference}"
            case "状态层数":
                text = f"消耗{self.reference}{self.amount}层"
            case "行动条":
                text = f"行动延后{self.amount}点"
            case "技能冷却":
                text = f"{self.reference}冷却增加{self.amount}次行动"
            case _:
                text = str(self.reference)
        return text + _shortfall_text(self.shortfall)


@dataclass(frozen=True)
class EffectSequence:
    steps: tuple[EffectDisplay, ...]
    bullet_prefix: str | None
    parenthesized: bool = False

    def text(self) -> str:
        body = ";然后".join(
            step if isinstance(step, str) else step.text() for step in self.steps
        )
        return f"({body})" if self.parenthesized else body


@dataclass(frozen=True)
class InlineEffectGroup:
    kind: str
    primary: EffectDisplay
    alternate: EffectDisplay | None = None
    outcome: EffectDisplay | None = None
    conditions: tuple[ListenerCondition, ...] = ()
    argument: DisplayValue = ""
    target: DisplayTarget = ""
    flag: bool = False
    options: tuple[EffectDisplay, ...] = ()
    bullet_prefix: str | None = None

    def text(self) -> str:
        primary = _effect_text(self.primary)
        alternate = _effect_text(self.alternate) if self.alternate is not None else ""
        match self.kind:
            case "条件执行":
                judge = "且".join(c if isinstance(c, str) else c.text() for c in self.conditions)
                return f"若{judge},则{primary}" + (f";否则{alternate}" if self.alternate is not None else "")
            case "遍历":
                return f"对{self.target}逐个执行:{primary}"
            case "重复执行":
                cap = "至多" if self.flag else ""
                return f"{cap}重复{self.argument}次:{primary}"
            case "事务执行":
                return f"一并{primary}" + (f";若不成立则{alternate}" if self.alternate is not None else "")
            case "尝试执行":
                outcome = _effect_text(self.outcome) if self.outcome is not None else ""
                if self.flag:
                    return f"{primary};然后无论成败,{outcome}"
                return f"{primary};若能则{outcome}" + (f";若不能则{alternate}" if self.alternate is not None else "")
            case "随机执行":
                replacement = "(抽取后放回)" if self.flag else ""
                body = " / ".join(map(_effect_text, self.options))
                return f"随机执行{self.argument}项{replacement}({body})"
        raise ValueError(self.kind)


def _effect_text(effect: EffectDisplay) -> str:
    return effect if isinstance(effect, str) else effect.text()


@dataclass(frozen=True)
class EffectHeading:
    kind: str
    prefix: str
    argument: str = ""
    amount: str = ""
    flag: bool = False
    conditions: tuple[ListenerCondition, ...] = ()
    target: DisplayTarget = ""

    def text(self) -> str:
        argument = self.target if self.kind == "遍历开始" else self.argument
        if self.kind == "条件开始" and self.conditions:
            argument = "若" + "且".join(
                condition if isinstance(condition, str) else condition.text()
                for condition in self.conditions
            )
        if self.kind == "事务开始" and argument:
            argument = f"[{argument}]"
        detail = "不重复" if self.flag else ""
        template = {
            "随机开始": "释放时,从以下{argument}项中{detail}随机触发{amount}项:",
            "随机之后": "随机效果结算后,依次执行:",
            "遍历开始": "对{argument}逐个结算:",
            "条件开始": "{argument},则依次执行:",
            "条件否则": "若不成立,则依次执行:",
            "尝试开始": "尝试依次执行:",
            "无论成败": "无论成败,都执行:",
            "尝试成功": "若能完成,则:",
            "尝试失败": "若不能完成,则:",
            "事务开始": "随后连续执行{argument}:",
            "事务失败": "若任一环节未完成,本次连续执行的消耗,计量和伤害全部回滚:",
        }[self.kind]
        return self.prefix + template.format(argument=argument, amount=self.amount, detail=detail)


@dataclass(frozen=True)
class AtomicChange:
    kind: str
    reference: DisplayReference
    target: DisplayTarget = ""
    mode: str = ""
    value: DisplayValue = ""
    limit: str = ""
    shortfall: bool | None = None
    default_value: bool = False
    destination: DisplayTarget = ""
    bullet_prefix: str | None = None

    def text(self) -> str:
        match self.kind:
            case "移除状态":
                return f"移除{self.reference}"
            case "追加攻击":
                return f"对{self.target}追加一次{self.value}倍威力攻击"
            case "转移伤害":
                return f"将{self.target}受到的{self.value}点伤害转移出去"
            case "取消事件":
                return "无效本次事件"
            case "转移资源":
                return f"将{self.target}的{self.value}点{self.reference}转移给{self.destination}"
            case "复制技能":
                return f"将{self.target}的{self.reference}复制给{self.destination}"
            case "修改事件数值":
                verb = "设为" if self.mode == "设置" else self.mode
                return f"本次事件的数值{verb}{self.value}"
            case "修改事件目标":
                return f"将本次事件的目标改为{self.target}"
            case "修改行动意图":
                match self.mode:
                    case "取消":
                        return "打断该次行动(控制)" if self.default_value else "取消该次行动"
                    case "行动":
                        return f"将该次行动改为{self.value}"
                    case "目标":
                        return f"将该次行动的目标改为{self.target}"
                    case "技能":
                        return f"将该次行动的技能改为{self.reference}"
                return f"将该次行动的{self.mode}改写"
            case "修改技能冷却":
                skill = f"{self.target}的{self.reference}冷却"
                if self.mode == "清空":
                    return f"{skill}清零"
                if self.mode == "设置":
                    return f"将{skill}设为{self.value}"
                verb = "增加" if self.mode == "增加" else "减少"
                amount = "1次" if self.default_value else self.value
                return f"{skill}{verb}{amount}行动"
            case "修改构筑计量":
                meter = f"[{self.reference}]"
                action = {"清空": "清零", "设置": "设为", "增加": "+"}.get(self.mode, "−")
                limit = f"(上限{self.limit})" if self.limit else ""
                return f"{meter}{action}{self.value}{limit}" + _shortfall_text(self.shortfall)
        raise ValueError(self.kind)


@dataclass(frozen=True)
class FormEffect:
    target: DisplayTarget
    name: str
    attributes: tuple[StatusAttributeChange, ...]
    bullet_prefix: str | None

    def text(self) -> str:
        details = _join([attribute.text() for attribute in self.attributes])
        return f"{self.target}进入[{self.name}]" + (f"({details})" if details else "")


@dataclass(frozen=True)
class SurvivalEffect:
    kind: str
    target: DisplayTarget
    resources: tuple[tuple[str, str], ...]
    bullet_prefix: str | None

    def text(self) -> str:
        if self.kind == "撤销行动":
            return "撤销本次行动"
        revive = self.kind == "复活"
        unit = "%" if revive else ""
        parts = _join([f"{name}{value}{unit}" for name, value in self.resources])
        if revive:
            return f"复活{self.target}" + (f"({parts})" if parts else "")
        return "抵挡一次致命伤害" + (f",并至少保留{parts}点" if parts else "")


EffectDisplay = (
    str | ActionGaugeEffect | ResourceEffect | AddStatusEffect | DamageEffect
    | TriggerSkillEffect | PayCostEffect | EffectSequence | InlineEffectGroup | EffectHeading | AtomicChange | FormEffect | SurvivalEffect
)


@dataclass(frozen=True)
class ProbabilityCondition:
    value: DisplayValue

    def text(self) -> str:
        return f"有{self.value}%概率"


@dataclass(frozen=True)
class ValueRead:
    kind: str
    owner: DisplayTarget
    reference: DisplayReference
    percent: str
    minimum: str
    maximum: str

    def text(self) -> str:
        reference, owner = self.reference, self.owner
        match self.kind:
            case "自身属性":
                source = f"{owner}{reference}"
            case "目标属性":
                source = f"{owner}的{reference}"
            case "构筑计量":
                source = f"[{reference}]"
            case "状态层数":
                source = f"[{reference}]层数"
            case "事件事实":
                source = f"本次事件的‹{reference}›"
            case "本次数值":
                source = "本次事件的数值"
            case "战斗记录":
                source = f"{owner}记录的‹{reference}›"
            case "保存结果":
                source = f"‹{reference}›"
            case "当前资源":
                source = f"{owner}当前{reference}"
            case "损失资源":
                source = f"{owner}已损失的{reference}"
            case "行动条":
                source = f"{owner}行动条"
            case "技能冷却":
                source = f"{owner}的{reference}冷却"
            case _:
                source = str(reference)
        value = source + (f"×{self.percent}%" if self.percent else "")
        return value + _value_limits_text(self.minimum, self.maximum)

    __str__ = text


@dataclass(frozen=True)
class ValueCalculation:
    left: DisplayValue
    right: DisplayValue
    operation: str
    minimum: str
    maximum: str

    def text(self) -> str:
        left, right = str(self.left), str(self.right)
        if self.operation == "乘方":
            value = f"{left}的{right}次方"
        elif self.operation in ("取小", "取大"):
            value = f"{left}与{right}{self.operation}"
        else:
            operator = CALC_PHRASES.get(self.operation, self.operation)
            value = f"{left}{operator}{right}"
        return value + _value_limits_text(self.minimum, self.maximum)

    __str__ = text


def _value_limits_text(minimum: str, maximum: str) -> str:
    labels = [f"{name}{value}" for name, value in (("最低", minimum), ("最高", maximum)) if value]
    return f"({_join(labels)})" if labels else ""


@dataclass(frozen=True)
class ValueRandom:
    lower: str
    upper: str
    rounded: bool

    def __str__(self) -> str:
        return f"{self.lower}至{self.upper}之间的随机值"


@dataclass(frozen=True)
class ValueAggregate:
    target: DisplayTarget
    operation: str
    operand: DisplayValue | None

    def __str__(self) -> str:
        label = {"最小": "最小值", "最大": "最大值", "平均": "平均值"}.get(
            self.operation, self.operation,
        )
        suffix = f"({self.operand})" if self.operand is not None else ""
        return f"{self.target}的{label}{suffix}"


DisplayValue = str | ValueRead | ValueCalculation | ValueRandom | ValueAggregate


def _without_self_prefix(value: DisplayValue) -> DisplayValue:
    """沿表达式的首项去掉与资源效果目标重复的「自身」。"""
    if isinstance(value, str):
        return value.removeprefix("自身")
    if isinstance(value, ValueRead):
        owner = value.owner
        if isinstance(owner, str):
            return replace(value, owner=owner.removeprefix("自身"))
        if not owner.single and not owner.count:
            return replace(value, owner=replace(owner, scope=owner.scope.removeprefix("自身")))
        return value
    if isinstance(value, ValueCalculation):
        return replace(value, left=_without_self_prefix(value.left))
    return value


@dataclass(frozen=True)
class NumericCondition:
    left: DisplayValue
    comparison: str
    right: DisplayValue

    def text(self) -> str:
        return f"{self.left}{self.comparison}{self.right}"


@dataclass(frozen=True)
class StatusCondition:
    owner: DisplayTarget
    name: str
    comparison: str
    stacks: str

    def text(self) -> str:
        prefix = f"{self.owner}的[{self.name}]"
        return f"{prefix}层数{self.comparison}{self.stacks}" if self.comparison else prefix


ListenerCondition = ProbabilityCondition | NumericCondition | StatusCondition | str


@dataclass(frozen=True)
class ListenerDisplay:
    observer: str
    camp: str
    event: str
    conditions: tuple[ListenerCondition, ...]
    limits: tuple[tuple[str, int], ...]
    effects: tuple[EffectDisplay, ...]


@dataclass(frozen=True)
class PassiveSkillDisplay:
    ordinal: str
    name: str
    listeners: tuple[ListenerDisplay, ...]


@dataclass(frozen=True)
class StandingAbilityDisplay:
    kind: str
    fields: Mapping[str, object]
    fixed_damage: FixedDamageRule | None = None


CardSection = tuple["SkillDisplay", ...] | tuple[PassiveSkillDisplay, ...] | tuple[StandingAbilityDisplay, ...]


@dataclass(frozen=True)
class SkillDisplay:
    ordinal: str
    name: str
    energy: float | None
    base_energy: float
    per_target_energy: float
    target_count: int
    cooldown: int | None
    maximum_uses: int | None
    costs: tuple[EffectDisplay, ...]
    effects: tuple[EffectDisplay, ...]

class CardText:
    """一张卡（或一枚战丹、一条伤势）的规则正文渲染器。"""

    def __init__(self, entity: Mapping[str, object], controls: Mapping | None = None) -> None:
        self.entity = entity
        self.controls = controls or {}
        self.unknown: list[str] = []
        self.statuses: dict[str, Mapping] = {}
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

        abilities = self.entity.get("能力")
        if not isinstance(abilities, Sequence) or isinstance(abilities, (str, bytes)):
            return {}
        actives = [item for item in abilities if item.get("能力") == "主动技能"]
        passives = [item for item in abilities if item.get("能力") == "被动技能"]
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
            if item.get("能力")
            not in (
                "主动技能",
                "被动技能",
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

        reactive = str(self.entity.get("功法类型") or "") == "应对"
        sections: dict[str, CardSection] = {}
        if actives:
            sections["应对" if reactive else "主动"] = tuple(
                self._skill_display(index, skill) for index, skill in enumerate(actives, 1)
            )
        if passives:
            visible = [(skill, self._passive_listeners(skill)) for skill in passives]
            visible = [(skill, listeners) for skill, listeners in visible if listeners]
            if visible:
                sections["触发" if reactive else "被动"] = tuple(
                    PassiveSkillDisplay(
                        _ordinal(index),
                        str(skill.get("名称") or "") if reactive else self._short_name(skill.get("名称")),
                        listeners,
                    )
                    for index, (skill, listeners) in enumerate(visible, 1)
                )
        standing = [
            StandingAbilityDisplay(
                item["能力"], item,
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
                }))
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
            name=self._short_name(skill.get("名称") or skill.get("编号")),
            energy=(base_cost + per_target * count if grouped else base_cost)
            if "精神消耗" in skill else None,
            base_energy=base_cost,
            per_target_energy=per_target,
            target_count=count if grouped else 0,
            cooldown=skill.get("冷却行动"),
            maximum_uses=skill.get("使用次数"),
            costs=tuple(self._effect_display(cost) for cost in skill.get("额外代价") or ()),
            effects=tuple(self._require_sequence(skill.get("效果"))),
        )

    def _short_name(self, value: object) -> str:
        """技能名在 JSON 里是 `卡名·短名`，文本里只写短名。"""

        text = str(value or "")
        if not text:
            return self._fallback("能力缺名称", "未命名")
        return text.rsplit("·", 1)[-1]

    def _passive_listeners(self, skill: Mapping) -> tuple[ListenerDisplay, ...]:
        """从被动技能提取监听事实。"""
        listeners = []
        for node in skill.get("效果") or ():
            if not isinstance(node, Mapping) or node.get("能力") != "监听事件":
                self._flag(
                    "被动技能.效果",
                    str(node.get("能力") if isinstance(node, Mapping) else node),
                )
                continue
            listeners.append(_listener_display(self, node))
        return tuple(listeners)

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
            ("每次全场主行动最多触发", "每回合"),
            ("自身行动间隔最多触发", "每回合自身行动"),
        ):
            count = node.get(field)
            if count is not None and (kind != "每回合自身行动" or count):
                limits.append((kind, int(count)))
        return tuple(limits)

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
        parts = [self._effect(node) for node in nodes]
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
                lines.append(self._effect_line(node, prefix))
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
        return text if bullet_prefix is None else f"•{bullet_prefix}{text};"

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
                return InlineEffectGroup(
                    "遍历", self._inline_block(node.get("效果")),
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
        ability = str(node.get("能力") or "")
        name = ABILITY_RENDERERS.get(ability)
        handler = getattr(self, name, None) if name else None
        if handler is None:
            return self._flag("原子能力", ability)
        return handler(node)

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
        就跟着变。序列按中文顿号连写，映射写成 `‹键=值›`。
        """

        if _is_nodes(node):
            return self._effect(node)
        if isinstance(node, (int, float)) and not isinstance(node, bool):
            return _format_number(node)
        if isinstance(node, Mapping):
            return (
                "‹"
                + ",".join(
                    f"{key }={self ._value (value )}" for key, value in node.items()
                )
                + "›"
            )
        if isinstance(node, (list, tuple)):
            return ",".join(self._value(item) for item in node)
        return str(node)

        # —— 目标 ——————————————————————————————————————————————

    def _target(self, node: object) -> str:
        if node is None:
            # 引擎的缺省：`目标` / `归属` / `接收目标` 省略 = 「当前目标」
            # （`mechanics.DEFAULT_TARGET_SCOPE`，一处声明；这里读同一个常量，不另写字面量）。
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
        phrase = RANGE_PHRASES.get(scope)
        if phrase is None:
            phrase = self._flag("选择目标.范围", scope)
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
            order=SORT_PHRASES.get(str(node.get("排序") or "默认"), ""),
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

    def _condition_number_fields(self, node: Mapping) -> NumericCondition:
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
        return self._condition_number_fields(node).text()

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
        relation = str(node.get("比较") or "等于")
        return f"{node['事实']}{relation}{self._value(node['值'])}"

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
        rendered = (
            _join([f"[{item }]" for item in labels])
            if isinstance(labels, Sequence)
            else ""
        )
        if relation in ("为空", "数量至少"):
            count = (
                f"{_format_number (node .get ('数量'))}个"
                if relation == "数量至少"
                else ""
            )
            return f"本次事件的事件标签{relation }{count }"
        return f"本次事件的事件标签{relation }:{rendered }"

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
                if source == "自身属性":
                    owner = "自身"
            case "构筑计量":
                reference = self._counter_display(node.get("计量"))
            case "状态层数":
                reference = str(node.get("状态"))
            case "事件事实":
                reference = str(node.get("事实"))
            case "战斗记录" | "保存结果":
                reference = str(node.get("名称"))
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
        value = self._display_value(node.get("数值")) if not coefficients else ""
        form = node.get("伤害形式")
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
            critical=not double and bool(node.get("能否暴击")),
            blockable=not double and bool(node.get("能否格挡")),
            unavoidable=not double and not bool(node.get("能否闪避", False)),
            limit=int(node.get("最多目标", 0) or 0),
            falloff=_format_number(falloff) if falloff < 1 else "",
            overflow=_format_number(overflow) if overflow > 0 else "",
            bullet_prefix=bullet_prefix,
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
        holder = node.get("状态") if isinstance(node.get("状态"), Mapping) else {}
        unit = str(holder.get("持续单位") or "")
        remaining = holder.get("剩余行动")
        duration = owner = ""
        if unit == "状态承受者行动":
            unit = ""
            duration = _format_number(remaining)
            owner = "自身" if str(target) == "自身" else "目标"
        elif unit != "整场战斗" and remaining is not None:
            duration = _format_number(remaining)
        falloff = float(node.get("群体衰减", 1.0) or 1.0)
        rule = self.controls.get(str(holder.get("控制类型") or ""), {})
        attributes = tuple(
            self._attribute_fields(key, value, force_percent=field == "效果")
            for field in ("属性", "效果")
            if isinstance(values := holder.get(field), Mapping)
            for key, value in values.items()
        )
        stack_limit = holder.get("层数上限")
        return AddStatusEffect(
            target=target,
            name=str(holder.get("名称") or holder.get("控制类型")),
            limit=int(node.get("最多目标", 0) or 0),
            duration_unit=unit,
            duration=duration,
            duration_owner=owner,
            falloff=_format_number(falloff) if falloff < 1 else "",
            controlled=bool(holder.get("是否控制") or holder.get("控制类型")),
            control_description=str(rule["说明"]) if rule.get("说明") else "",
            action_limits=tuple(
                ACTION_LIMIT_PHRASES.get(str(item), str(item))
                for item in holder.get("行动限制") or ()
            ),
            stack_limit=_format_number(stack_limit) if stack_limit is not None else "",
            attributes=attributes,
            bullet_prefix=bullet_prefix,
        )

    def _ability_add_status(self, node: Mapping) -> str:
        return self._add_status_fields(node).text()

    @staticmethod
    def _attribute_fields(key: object, value: object, *, force_percent: bool = False) -> StatusAttributeChange:
        name = str(key)
        number = float(value)
        return StatusAttributeChange(
            name, _format_number(abs(number)), not number >= 0,
            force_percent or not is_base_attribute(name),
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
            return (
                f"消耗{state_ }{_format_number (node .get ('层数'))}层"
                + self._short_fall(node)
            )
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
                kind, "", target="伤害来源" if str(target) == "事件来源" else target,
                value=_format_number(node.get("威力倍率")), bullet_prefix=bullet_prefix,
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
        return f"提升{_percent(node.get('百分比'))}{node.get('属性')}"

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
        return f"为本次事件{way }事件标签:{rendered }"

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
        return TriggerSkillEffect(
            "触发者" if str(target) == "事件来源" else target,
            self._skill_selection(node.get("技能")),
            bool(node.get("忽略代价")),
            bool(node.get("忽略冷却")),
            bullet_prefix,
        )

    def _ability_trigger_skill(self, node: Mapping) -> str:
        return self._trigger_skill_fields(node).text()

    def _ability_record_combat_fact(self, node: Mapping) -> str:
        """「把当时的某个值记进一份历史」。

        原句式 `记录{owner}的‹史›为[值]（追加）（保留8条）` 读起来像
        「把值赋给史」，实际是**追加一条当时的快照**；两个括号挤在一起也分不清
        哪个是方式、哪个是保留上限。改成一句能读懂的：
        `将当时的[太乙归元]追加记入自身的‹逆生史›（只留最近8条）`。
        """

        # 引擎的缺省：`归属` 省略 = 效果来源自己（`_ability_record_fact` 取 `[source]`）；
        # `方式` 省略 = 追加。两者都照引擎写，不另立说法。
        owner = self._target(node.get("归属")) if node.get("归属") else "自身"
        way = {
            "追加": "追加记入",
            "覆盖": "覆盖为",
            "累加": "累加",
            "清空": "清空",
        }.get(str(node.get("方式") or "追加"), "记入")
        value = node.get("值")
        # 「当时的」只对**读取出来的量**成立（读计量/读血气…）；值是常量时不能这么说
        # （实测战丹写成「将当时的1累加进…」不通）。
        is_read = isinstance(value, Mapping) and value.get("能力") == "读取数值"
        if value is None:
            text = f"{way }{owner }的‹{node .get ('名称')}›"
        elif is_read:
            text = (
                f"将当时的{self ._value (value )}{way }{owner }的‹{node .get ('名称')}›"
            )
        else:
            # 「累加」要带「进」，否则「把1累加自身的‹X›」不成句。
            link = "进" if way == "累加" else ""
            text = f"把{self ._value (value )}{way }{link }{owner }的‹{node .get ('名称')}›"
        if node.get("保留数量") is not None:
            text += f"(只留最近{_format_number (node ['保留数量'])}条)"
        return text

    def _ability_modify_battle_relation(self, node: Mapping) -> str:
        # 引擎的缺省：`方式` 省略 = 建立（`_ability_modify_relation`），不是解除。
        way = "解除" if str(node.get("方式") or "建立") == "解除" else "建立"
        left = self._target(node.get("一方"))
        right = self._target(node.get("另一方"))
        return f"在{left }与{right }之间{way }关联‹{node .get ('名称')}›"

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
            return f"移除战场规则‹{name }›"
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
        return f"添加战场规则‹{name }›" + (f":{inner }" if inner else "")

    def _ability_save_result(self, node: Mapping) -> str:
        """把某一步的结果存下来给后面用。

        原句 `记为‹逆生果›` 没说值从哪来——读的人得自己猜。实际上 `来源`
        只有两种：`上个效果`（141 处）与 `指定值`（13 处）。
        """

        if str(node.get("来源") or "") == "指定值":
            return f"把{self ._value (node .get ('值'))}存为‹{node .get ('名称')}›"
        return f"把上一步的结果存为‹{node .get ('名称')}›"

    def _form_fields(self, node: Mapping, *, bullet_prefix: str | None = None) -> FormEffect:
        target = self._display_target(node.get("目标"))
        definition = node.get("定义") if isinstance(node.get("定义"), Mapping) else {}
        attributes = tuple(
            self._attribute_fields(key, value, force_percent=field == "百分比变化")
            for field in ("属性变化", "百分比变化")
            if isinstance(values := node.get(field) or definition.get(field), Mapping)
            for key, value in values.items()
        )
        return FormEffect(target, str(node.get("形态")), attributes, bullet_prefix)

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
        「改为己方方」（实测 1 处）。把名字放进 `‹›`、阵营二字明写，就不会粘。
        """

        target = self._target(node.get("目标"))
        field = str(node.get("字段") or "")
        if node.get("归属目标"):
            return f"将{target }的{field }改到{self ._target (node ['归属目标'])}"
        return f"将{target }的{field }改到‹{node .get ('阵营')}›"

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

    def _ability_iterate_targets(self, node: Mapping) -> str:
        return f"对{self ._target (node .get ('目标'))}逐个执行:{self ._block (node .get ('效果'))}"

    def _ability_repeat(self, node: Mapping) -> str:
        times = self._value(node.get("次数"))
        head = f"至多重复{times }次" if node.get("失败时停止") else f"重复{times }次"
        return f"{head }:{self ._block (node .get ('效果'))}"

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


def _shortfall_text(value: object) -> str:
    if value is True:
        return "(不足则本次不结算)"
    if value is False:
        return "(不足则按实际值结算)"
    return ""


_ASCII_PUNCT = str.maketrans({
    "：": ":", "，": ",", "。": ".", "；": ";",
    "（": "(", "）": ")", "！": "!", "？": "?",
    "–": "-", "—": "-", "−": "-",
    "、": ",", "「": "[", "」": "]", "【": "[", "】": "]",
    "•": "·", "　": "  ",
})


def _ascii(text: object) -> str:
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
            parts.append(
                f"耗神{_format_number(skill.energy)}({_format_number(skill.base_energy)}"
                f"＋每目标{_format_number(skill.per_target_energy)}×{skill.target_count})"
            )
        else:
            parts.append(f"耗神{_format_number(skill.energy)}")
    if skill.cooldown is not None:
        parts.append(f"冷却{skill.cooldown}回合")
    head = f"{skill.ordinal}[{skill.name}]"
    if parts:
        head += ":" + ",".join(parts) + "."
    lines = [head]
    if skill.maximum_uses is not None:
        lines.append(f"整场最多施展{skill.maximum_uses}次.")
    for cost in skill.costs:
        text = _effect_text(cost)
        if text:
            lines.append(f"发动:{text}")
    for effect in skill.effects:
        lines.extend(_card_effect_lines(effect))
    return lines


def _card_listener_lines(listener: ListenerDisplay, *, show_observer: bool = False) -> list[str]:
    head = "每当"
    if show_observer and listener.observer:
        head += f"(观察角色:{listener.observer})"
    camp = "任意角色" if listener.camp == "任意" else listener.camp
    head += f"{camp}{listener.event}"
    conditions = [condition if isinstance(condition, str) else condition.text()
                  for condition in listener.conditions]
    if conditions:
        head += "且" + "且".join(conditions)
    if listener.limits:
        parts = []
        for kind, count in listener.limits:
            if kind == "同一连锁" and count == 0:
                parts.append("同一连锁不限次数")
            elif kind == "整场":
                parts.append(f"整场最多发动{count}次")
            else:
                parts.append(f"限{count}次")
        head += "(" + ",".join(parts) + ")"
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
        line = f"伤害 ×{_format_number(multiplier)}"
        condition = damage.condition if damage is not None else None
        if condition is not None:
            if condition.gender:
                line += f" · 目标性别为{condition.gender}"
            if condition.status:
                line += f" · 目标带{condition.status}"
            if condition.status_category:
                line += f" · 目标带{condition.status_category}状态"
            if condition.has_shield is True:
                line += " · 目标有护盾"
            if condition.has_shield is False:
                line += " · 目标无护盾"
            if condition.health_ratio_at_most is not None:
                line += f" · 目标血气不高于{_format_number(condition.health_ratio_at_most * 100)}%"
            if condition.health_ratio_at_least is not None:
                line += f" · 目标血气不低于{_format_number(condition.health_ratio_at_least * 100)}%"
            if condition.level_above_source:
                line += " · 目标等级高于自身"
        return [line]
    if kind == "固定破盾":
        return ["造成的伤害无视护盾."]
    if kind == "百分比加成":
        return [f"提升{_format_number(fields.get('百分比', 0))}%{fields.get('属性', '')}."]
    if kind == "固定目标优先":
        return [f"目标优先:{fields.get('排序', '')}."]
    if kind == "固定属性加成":
        rows = [
            f"{'降低' if number < 0 else '提升'}{_format_number(abs(number))}{'%' if percent else ''}{name}"
            for name, number, percent in fields.get("条目", ())
        ]
        return [",".join(rows)] if rows else []
    return [f"〈未支持:{kind}〉"]


def card_lines(
    sections: Mapping[str, CardSection], *, show_observer: bool = False,
) -> list[str]:
    """把卡面栏目渲染成最终文本行；聊天与网页共用这一份措辞。"""

    headings = {
        "主动": "主动能力", "应对": "应对能力", "被动": "被动能力",
        "触发": "触发能力", "常驻": "常驻能力",
    }
    lines: list[str] = []
    for kind, rows in sections.items():
        if not rows:
            continue
        heading = headings.get(kind)
        if heading:
            lines.append(heading)
        for row in rows:
            if isinstance(row, SkillDisplay):
                lines.extend(_card_skill_lines(row))
            elif isinstance(row, PassiveSkillDisplay):
                lines.append(f"{row.ordinal}[{row.name}]")
                for listener in row.listeners:
                    lines.extend(_card_listener_lines(listener, show_observer=show_observer))
            else:
                lines.extend(_card_standing_lines(row))
    return [_ascii(line) for line in lines]


def effect_lines(effects: Sequence[EffectDisplay]) -> list[str]:
    """把效果序列渲染成最终文本行；查看页的丹药与环境共用。"""

    lines: list[str] = []
    for effect in effects:
        lines.extend(_card_effect_lines(effect))
    return [_ascii(line) for line in lines]


def listener_lines(
    listeners: Sequence[ListenerDisplay], *, show_observer: bool = False,
) -> list[str]:
    """把监听序列渲染成最终文本行；查看页的丹药与环境共用。"""

    lines: list[str] = []
    for listener in listeners:
        lines.extend(_card_listener_lines(listener, show_observer=show_observer))
    return [_ascii(line) for line in lines]


def card_display_sections(
    entity: Mapping[str, object], controls: Mapping | None = None,
) -> dict[str, CardSection]:
    """返回查看页的能力栏目，主动和应对保留技能字段。"""
    sections = CardText(entity, controls).display_sections()
    return {
        kind: rows if kind in {"主动", "应对", "被动", "触发", "常驻"}
        else tuple(_ascii(line).rstrip(";") for line in rows)
        for kind, rows in sections.items()
    }


def card_line(text: str) -> str:
    return _ascii(text).rstrip(";")


def environment_effects(
    stage: Mapping[str, object], controls: Mapping | None = None,
) -> tuple[tuple[EffectDisplay, ...], tuple[ListenerDisplay, ...]]:
    """保留入阶能力的顺序与常驻监听边界，复用卡面的递归能力解释。"""
    renderer = CardText(stage, controls)
    entry: list[EffectDisplay] = []
    for node in stage["入阶能力"]:
        effect = renderer._effect_display(node)
        if effect:
            entry.append(_ascii(effect) if isinstance(effect, str) else effect)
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
    )


def listener_display(
    holder: Mapping[str, object], controls: Mapping | None = None,
) -> tuple[ListenerDisplay, ...]:
    """解释状态承载的监听，保留触发条件与效果的边界。"""
    renderer = CardText(holder, controls)
    return tuple(_listener_display(renderer, node) for node in holder.get("监听") or ())


__all__ = ["CardText", "ListenerDisplay", "card_lines", "effect_lines", "listener_lines", "environment_effects", "listener_display", "card_display_sections"]
