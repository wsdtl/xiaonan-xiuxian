"""卡面展示对象与措辞，由 card_text 从原子能力树装配。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from .fixed_rules import FixedDamageRule


#: 二元计算的写法；乘方与取小/取大另有句式，不走这张表。
CALC_PHRASES = {
    "相加": "+",
    "相减": "−",
    "相乘": "×",
    "相除": "÷",
}


def _join(items: Sequence[str], separator: str = ",") -> str:
    return separator.join(item for item in items if item)


def _shortfall_text(value: object, *, proportional: bool = False) -> str:
    """「不足」怎么写。

    `proportional` 表示消耗量是按当前值算出来的比例（「护盾×25%」）——
    这种数永远 ≤ 当前值，不可能不足，写出来只是个永远不成立的括号。
    """

    if proportional:
        return ""
    if value is True:
        return "(不足则本次不结算)"
    if value is False:
        return "(不足则按实际值结算)"
    return ""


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
        # 引擎里「方式=增加」是推后行动（延后债增加、变慢），「方式=减少」是拉条
        # （还延后债、加进度、提前出手）。文案统一成带正负号的「行动条 ±N」：
        # 「+N」=拉条（提前）、「-N」=推后（延后），与现有文档符号方向相反是
        # 用户 2026-12-06 明确改定的约定，别改回去。全英文半角标点。
        if self.mode == "增加":
            control = " (控制)" if self.controlled else ""
            return f"{self.target}行动条 -{self.value}{control}"
        if self.mode == "减少":
            return f"{self.target}行动条 +{self.value}"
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
        value = str(self.value)
        # 数值本身常常写成「当前目标当前护盾×25%」，主语和目标已经出现在句首，
        # 直接拼就是「当前目标消耗当前目标当前护盾×25%点护盾」——三个主语。
        for prefix in (f"{self.target}当前", f"{self.target}"):
            if value.startswith(prefix):
                value = value[len(prefix):]
                break
        # 数值里已经点名了资源（「护盾×25%」）时句尾不再重复；但「血气上限×10%」
        # 里的「血气」只是属性名的一部分，仍要补出「点血气」。
        unit = "" if f"{self.resource}×" in value else f"点{self.resource}"
        if self.mode == "设置资源":
            return f"将{self.target}的{self.resource}设为{value}"
        if self.mode == "消耗资源":
            return f"{self.target}消耗{value}{unit}" + _shortfall_text(
                self.shortfall, proportional="×" in value and "%" in value,
            )
        restrictions = []
        if self.limit:
            restrictions.append(f"最多{self.limit}个目标")
        if self.falloff:
            restrictions.append(f"第2个起逐个×{self.falloff}")
        if self.total_limit:
            restrictions.append(f"总量上限{self.total_limit}")
        suffix = f"({_join(restrictions)})" if restrictions else ""
        if self.resource == "护盾":
            # 护盾不是「用掉就少一截的储备」，写「恢复」玩家会读成回血；设计上这是
            # 承伤之前给自己**加一层**能吃掉伤害的东西，动词用「获得」（引擎的
            # `获得护盾前/后` 事件也是这个词，见 `规则/资源.json`）。
            if _percent_form(self.value):
                # 「血气上限×14%点护盾」的「点」是错的：这个数本身是按上限的百分比算出来的，
                # 再加量词就读成「点点护盾」（`玩家语言映射.md` E7）。
                return f"{self.target}获得相当于{value}的{self.resource}{suffix}"
            return f"{self.target}获得{value}点{self.resource}{suffix}"
        if _percent_form(self.value):
            # 和护盾同理：「血气上限×10%点血气」的「点」加上百分比就成双量词了。
            return f"{self.target}恢复相当于{value}的{self.resource}{suffix}"
        return f"{self.target}恢复{value}{unit}{suffix}"


@dataclass(frozen=True)
class StatusAttributeChange:
    name: str
    magnitude: str
    decreasing: bool
    percent: bool
    percentage_points: bool = False

    def text(self, *, precise: bool = False) -> str:
        verb = "降低" if self.decreasing else "提升"
        unit = "%" if self.percent else ""
        if precise:
            return f"{self.name}{verb}{self.magnitude}{'个百分点' if self.percentage_points else unit}"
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
    #: 状态自带监听的效果摘要（`状态.监听`）。不写出来玩家只看见「施加[X](持续2次行动)」，
    #: 完全不知道 X 做什么——`青莲灼烧` 的正文原本就丢在这里。
    listener: str = ""
    #: 一次施加的层数（`状态.层数`）。可叠层状态据此标 ×N，不再靠「重复 N 条」识别。
    stacks: int = 1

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
        # 状态自带的效果是一句独立的话（什么时候、受到什么），和「持续N次行动」这类限定
        # 不是同类项，用 `;` 断开，免得读成又一个限定：`(持续2次行动;行动开始时受到…)`。
        body = _join(details)
        if self.listener:
            body = f"{body};{self.listener}" if body else self.listener
        attributes = _join([attribute.text() for attribute in self.attributes])
        if attributes:
            body = f"{body},{attributes}" if body else attributes
        suffix = f"({body})" if body else ""
        # 「当前目标获得[X]」没有动作，读起来像目标自己长出来的；补个动词。
        return f"对{self.target}施加[{self.name}]{suffix}"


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
    #: 该次事件打的是哪条命（血气 / 神魂 / 精神 / 护盾）。缺省或 `血气` 是绝大多数，
    #: 写出来全是噪音；神魂 / 精神 / 护盾必须写——打神魂和打血气是两种威胁，
    #: 同形的句子会让玩家按气血去算（`佛怒火莲` 的 `蓄焰灼魂` 就吃过这个亏）。
    resource: str = ""
    #: 跟默认值相反才写的三项：暴击、格挡、闪避都默认生效，关掉才写。
    unblockable: bool = False
    uncritical: bool = False

    def body(self) -> str:
        """伤害本体（不含目标与限定）：`攻击×300%的伤害`。

        `text()` 与「状态自带监听」的摘要共用这一句，避免同一个伤害有两套说法。
        """

        if self.double:
            return f"{self.value}点双资源伤害,同时削减气血与神魂"
        if self.coefficients:
            # 两段系数与两种资源**一一对应**：攻击系数打血气、神识系数打神魂。
            # 两段并存时必须逐段点名资源——合并成「同时削减气血与神魂」会丢掉这个
            # 对应关系，玩家不知道哪段打哪条命，而神魂是第二条命，读错资源等于整套
            # 数值判断失效。只有一段时按那一段的资源命名：气血是缺省（不写），
            # 神魂必须写。
            if self.attack and self.soul:
                return f"{self.attack}倍攻击的血气伤害与{self.soul}倍神识的神魂伤害"
            if self.soul:
                return f"{self.soul}倍神识的神魂伤害"
            if self.attack:
                return f"{self.attack}倍攻击的伤害"
            return "0伤害"
        # `数值` 是算式时写「相当于…之和」：这条路径是**算出同一个数再结算一次**
        # （`mechanics._damage_components` 只交出一条分量、一条资源），不是分两段
        # 打在两条命上。直接写 `攻击×300%+神识×210%的伤害`，玩家会读成四则运算连写、
        # 或者读成两段分别结算。
        value = self.value.total() if isinstance(self.value, ValueCalculation) else str(self.value)
        return f"{value}的{self.resource}{self.form}伤害"

    def details_text(self) -> str:
        """伤害的限定，逗号连排；括号由调用方加。"""

        # 只写与默认相反的。暴击、格挡默认生效，印「可暴击」「可格挡」是噪音；
        # 闪避默认不生效，所以只在数据显式关掉判定时才印「不可闪避」。
        details = [name for enabled, name in (
            (self.ignore_defense, "无视防御"),
            (self.unblockable, "不可格挡"),
            (self.uncritical, "不可暴击"),
            (self.unavoidable, "不可闪避"),
        ) if enabled]
        if self.limit:
            details.append(f"最多{self.limit}个目标")
        if self.falloff:
            # 「逐个」才说得清是连续递减（第3个再乘一次），「每目标」会被读成每个都乘。
            details.append(f"第2个起逐个×{self.falloff}")
        if self.overflow:
            details.append(f"溢出{self.overflow}%给下一个目标")
        return _join(details)

    def text(self) -> str:
        details = self.details_text()
        suffix = f"({details})" if details else ""
        return f"对{self.target}造成{self.body()}{suffix}"


@dataclass(frozen=True)
class TriggerSkillEffect:
    target: DisplayTarget
    skill: DisplayReference
    ignore_cost: bool
    ignore_cooldown: bool
    bullet_prefix: str | None
    #: 被调用技能的效果摘要。卡面写「令自身施展[三千雷动]」而不说它做什么，
    #: 玩家得往上翻到那个能力条目才知道；能查到就附一句。
    summary: str = ""
    #: 自身触发且被触发的就是本卡那条技能时，直接说它做了什么，不再写「施展[X]」。
    inline_effect: bool = False

    def text(self) -> str:
        marks = _join([
            text for enabled, text in (
                (self.ignore_cost, "不消耗精神"), (self.ignore_cooldown, "无视冷却"),
            ) if enabled
        ])
        suffix = f"({marks})" if marks else ""
        if self.inline_effect:
            # 「令自身施展[三千雷动],行动提前25点」等于把同一件事说两遍。
            # 玩家要的是「这招做了什么」，不是「这招调用了哪个函数」。
            return self.summary + suffix
        # 「令触发者施展[X]」读起来像命令敌人用我的招式；实际执行是技能拥有者出手、
        # 触发者只是被打的目标（`_ability_trigger_skill` 里 source 恒为持有者，
        # 事件来源只进 target）。受事者用「对」，施动者才用「令」。
        receiver = str(self.target)
        if receiver in ("触发者", "其", "该角色", "事件来源", "事件承受者"):
            body = f"对{receiver}施展{self.skill}"
        else:
            body = f"令{receiver}施展{self.skill}"
        if self.summary:
            body += f",{self.summary}"
        return body + suffix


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
                # 层数不够就不会发生，这是常识；写「(不足则本次不结算)」反而像
                # 在承诺「可以放，只是不生效」，跟前面「层数达到N时」互相打架。
                return f"消耗{self.reference}{self.amount}层"
            case "行动条":
                text = f"行动条 -{self.amount}"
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
                # `若A则若B则X否则Y否则若C则Z` 这样的嵌套原本压成一句，四个「否则」
                # 连排，玩家读不出层级。三条以上分支时摊成 `●条件: 结果` 列表，
                # 内层用缩进归属外层——和卡牌的「●N次: 效果」一个读法。
                # 只有 if-else 两句时保持原句，摊开反而更占版面。
                chain = _condition_chain(self)
                if len(chain) >= 3:
                    return "\n".join(chain)
                judge = "且".join(c if isinstance(c, str) else c.text() for c in self.conditions)
                return f"若{judge},则{primary}" + (f";否则{alternate}" if self.alternate is not None else "")
            case "遍历":
                return f"对{self.target}逐个执行:{primary}"
            case "重复执行":
                # 次数写 1 时「重复」二字只会让人以为要再做一次；直接给效果。
                if not self.flag and str(self.argument).strip() == "1":
                    return primary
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


def _unwrap_single(node: EffectDisplay | None) -> EffectDisplay | None:
    """把只包一个步骤的 `EffectSequence` 拆开。

    引擎里 `否则` 常常写成 `[{条件执行...}]` 这种单元素数组，转换后是
    `EffectSequence(steps=(条件执行,))`；不解包就会被当成普通文本拼成一串
    `●A: ●B: ...`，层级全丢。
    """
    while isinstance(node, EffectSequence) and len(node.steps) == 1:
        node = node.steps[0]
    return node


def _condition_chain(group: "InlineEffectGroup", depth: int = 0) -> list[str]:
    """把 if / else-if 链摊成 `●条件：结果` 列表。

    `条件执行` 允许把另一个 `条件执行` 放进 then 或 else，渲染时就串成
    `若A则若B则X;否则Y;否则若C则Z`。这里把 else 链拉平，then 里的条件用缩进归属，
    玩家从上往下读就知道每一层在哪个条件下成立。
    """
    branches: list[str] = []
    indent = "  " * depth
    node: EffectDisplay | None = _unwrap_single(group)
    while isinstance(node, InlineEffectGroup) and node.kind == "条件执行":
        judge = "且".join(c if isinstance(c, str) else c.text() for c in node.conditions)
        body = _unwrap_single(node.primary)
        if isinstance(body, InlineEffectGroup) and body.kind == "条件执行":
            branches.append(f"{indent}●{judge}:")
            branches.extend(_condition_chain(body, depth + 1))
        else:
            # 分支自己已经用 `●` 起头，外面再套一层 `(...)` 只是多一层壳；
            # 多步骤之间用「,再」断开，比 `(A;然后B)` 好读。
            if isinstance(body, EffectSequence) and len(body.steps) > 1:
                steps = [step if isinstance(step, str) else step.text() for step in body.steps]
                # 同一分支里「对当前目标造成 A,再对当前目标造成 B」把主语说了两遍；
                # 第二步起省掉，读者知道还是同一个人。这是碧蓝幻想技能描述的写法。
                head = steps[0]
                repeats = [s[len("对当前目标"):] if s.startswith("对当前目标") else s
                           for s in steps[1:]]
                tail = "".join(f",再{s}" for s in repeats)
                branches.append(f"{indent}●{judge}: {head}{tail}")
            else:
                branches.append(f"{indent}●{judge}: {_effect_text(body)}")
        node = _unwrap_single(node.alternate)
    if node is not None:
        # 顶层这一条是「遍历里没被任何名次条件命中」的意思（`●其余:` = 其余名次）。
        # 内层的兜底只是「上面那些条件都不成立」，写「其余」会和顶层那句撞成两个意思
        # 完全不同的「其余」，玩家会把「没蓄势的 220%」读成「第5名之后的 52%」。
        keyword = "否则" if depth else "其余"
        branches.append(f"{indent}●{keyword}: {_effect_text(node)}")
    return branches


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
                # 与技能一击同形的双系数写法；只打血气。
                # 不写「不吃暴击闪避」这类：追加本来就没有判定段，没有「关掉」这回事，
                # 写出来反而像多了一条特殊属性。
                return f"对{self.target}追加一次{self.value}的血气伤害"
            case "转移伤害":
                # `999999` 是数据里表示「整段伤害」的占位，写成点数玩家会以为有个具体数字。
                amount = (
                    "全部"
                    if str(self.value) in ("999999", "999999.0")
                    else f"{self.value}点"
                )
                # `事件来源` 是引擎取值词，玩家读不懂；跟「触发技能」统一叫触发者。
                source = "触发者" if str(self.target) == "事件来源" else str(self.target)
                return f"将{source}受到的{amount}伤害转移出去"
            case "取消事件":
                return "无效本次事件"
            case "转移资源":
                return f"将{self.target}的{self.value}点{self.reference}转移给{self.destination}"
            case "复制技能":
                return f"将{self.target}的{self.reference}复制给{self.destination}"
            case "修改事件数值":
                # 「本次事件的数值」是引擎里的说法；玩家只看到某一下伤害，
                # 条件与效果里统一叫该次事件。
                if self.mode == "乘算":
                    return f"伤害数值×{self.value}%"
                verb = "设为" if self.mode == "设置" else self.mode
                return f"伤害数值{verb}{self.value}"
            case "修改事件目标":
                return f"将伤害的目标改为{self.target}"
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
    #: `每场战斗最多切换` 的上限；空表示不限。
    switch_limit: str = ""

    def text(self) -> str:
        details = _join([attribute.text() for attribute in self.attributes])
        # 「每场战斗最多切换1次」是决策信息：这条用掉就没有了，玩家必须知道。
        limit = f"整场只能进入{self.switch_limit}次" if self.switch_limit else ""
        parts = _join([details, limit], ",")
        return f"{self.target}进入[{self.name}]" + (f"({parts})" if parts else "")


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
                # 「自身攻击×300%」里「自身」是默认主语，省掉读作「攻击×300%」；
                # 目标一侧仍写「目标的攻击」，两者不会混。
                source = f"{reference}" if str(owner) == "自身" else f"{owner}{reference}"
            case "目标属性":
                # `_without_self_prefix` 会把「自身」剥掉（避免和资源效果的目标重复），
                # 剥完 owner 变空，这里再拼「的」就成了「的血气上限×14%」。
                # 「其」是代词（循环范围里「当前那一个」），后面不加「的」——「其血气上限」。
                owner_text = str(owner)
                source = reference if owner_text in ("", "其") else f"{owner_text}的{reference}"
            case "构筑计量":
                source = f"[{reference}]"
            case "状态层数":
                source = f"[{reference}]层数"
            case "事件事实":
                # 字段名本身是人话，外面再加「本次事件的」才把它变成内部词。
                # `伤害前血气` 再顺一下：玩家读的是「受伤之前」。
                source = str(reference).replace("伤害前", "受伤前")
            case "本次数值":
                # 指的就是这一击的伤害量，写「伤害数值」比「本次数值」具体。
                source = "伤害数值"
            case "战斗记录":
                # 卡面主语默认就是技能主人，条件里再写「自身的[X]等于1」每行一遍
                # 只是噪音；省略后是「[X]等于1」。目标是别人时仍写全，避免混淆。
                if str(owner) == "自身":
                    source = f"[{reference}]"
                else:
                    source = f"{owner}的[{reference}]"
            case "保存结果":
                source = f"[{reference}]"
            case "当前资源":
                # 「当前目标当前护盾」把「当前」说了两遍：owner 已经是「当前目标」，
                # 再说一次就成结巴。owner 里带「当前」时只保留资源名。
                source = f"{owner}{reference}" if "当前" in str(owner) else f"{owner}当前{reference}"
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

    def total(self) -> str:
        """把整条算式读成**一个数**：`相当于攻击×300%与神识×210%之和`。

        用在「这个量是多少」的位置上（如伤害的数值）。算式连写（`A+B`）在那里读不出
        「算完再结算一次」还是「分两段各结算一次」——只有说明「是谁与谁的和」才排除歧义。
        真正的分段结算是另一条数据路径（`攻击系数` / `神识系数`，两段分别打在两条命上），
        两者写法必须不同，否则玩家分不清。
        """

        left, right = str(self.left), str(self.right)
        if self.operation == "乘方":
            return f"相当于{left}的{right}次方" + _value_limits_text(self.minimum, self.maximum)
        phrase = _TOTAL_PHRASES.get(self.operation)
        if phrase is None:
            operator = CALC_PHRASES.get(self.operation, self.operation)
            return f"相当于{left}{operator}{right}" + _value_limits_text(self.minimum, self.maximum)
        return (
            f"相当于{left}{phrase.format(right=right)}"
            + _value_limits_text(self.minimum, self.maximum)
        )

    __str__ = text


#: 算式读成「一个数」时的说法；`text()` 仍按算式连写，供不涉及分段歧义的位置使用。
_TOTAL_PHRASES = {
    "相加": "与{right}之和",
    "相减": "与{right}之差",
    "相乘": "与{right}之积",
    "相除": "与{right}之商",
    "取小": "与{right}中较小者",
    "取大": "与{right}中较大者",
}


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


def _percent_form(value: DisplayValue) -> bool:
    """这个数值是不是按百分比算出来的（`血气上限×14%`）。

    按比例算出来的量本身就是点数，后面再加「点」这个量词会读成「点点」（`玩家语言映射.md` E7）。
    """

    if isinstance(value, ValueRead):
        return bool(value.percent)
    if isinstance(value, ValueCalculation):
        return _percent_form(value.left) or _percent_form(value.right)
    return isinstance(value, str) and "%" in value


#: 比较词的书面写法。`等于` / `大于等于` 是编程语感，中文里说「为」「达到」。
_COMPARISON_TEXT = {
    "等于": "为",
    "大于等于": "达到",
    "小于等于": "不超过",
    "不等于": "不为",
}


@dataclass(frozen=True)
class NumericCondition:
    left: DisplayValue
    comparison: str
    right: DisplayValue

    def text(self) -> str:
        op = _COMPARISON_TEXT.get(self.comparison, self.comparison)
        # 0/1 标记型计量（`焚诀蓄势`/`护体已用`）玩家关心「有还是没有」，
        # 「为1」读不出这件事办没办。计数型不会走到这里——遍历里的累加已经在
        # `_iteration_rank` 被读成「第N名」了。
        right = str(self.right)
        if op == "为" and right in ("1", "0"):
            return f"{self.left}{'已获得' if right == '1' else '未获得'}"
        return f"{self.left}{op}{self.right}"


@dataclass(frozen=True)
class StatusCondition:
    owner: DisplayTarget
    name: str
    comparison: str
    stacks: str

    def text(self) -> str:
        # 卡面主语默认就是技能持有者，条件行首再写一遍「自身的」是噪音；
        # 目标是别人时「目标的」必须留（含不含自己在这里是两种构筑）。
        owner = "" if str(self.owner) == "自身" else str(self.owner)
        if not self.comparison:
            # 没有层数比较时原样返回「当前目标的[青莲灼烧]」，没有谓语，
            # 读不出是「有还是无」；补成一句能读的。
            return f"{owner}带有[{self.name}]"
        op = _COMPARISON_TEXT.get(self.comparison, self.comparison)
        prefix = f"{owner}的[{self.name}]" if owner else f"[{self.name}]"
        return f"{prefix}层数{op}{self.stacks}"


ListenerCondition = ProbabilityCondition | NumericCondition | StatusCondition | str


@dataclass(frozen=True)
class ListenerDisplay:
    observer: str
    camp: str
    event: str
    conditions: tuple[ListenerCondition, ...]
    limits: tuple[tuple[str, int], ...]
    effects: tuple[EffectDisplay, ...]
    #: 事件名（`事件短语.json` 的键）。`event` 是译好的时机短语，方向、有没有承受位
    #: 这类判断要按事件名查，不能拿短语反推。
    event_key: str = ""


@dataclass(frozen=True)
class PassiveSkillDisplay:
    ordinal: str
    name: str
    listeners: tuple[ListenerDisplay, ...]
    #: 条目类型词：`应对`（功法）/ `应式`（真意）。两者入链方式不同，
    #: 卡面必须分开说，否则玩家以为它们同一条链里排队。
    label: str = "应对"
    #: 极版：条目类型词前加「极」（极应对 / 极应式）。
    extreme: bool = False
    #: 应对独立带代价（功法应对才有，真意应式为 None）。与主动技能同栏位格式。
    energy: float | None = None
    cooldown: int | None = None


@dataclass(frozen=True)
class StandingAbilityDisplay:
    kind: str
    fields: Mapping[str, object]
    #: 常驻是这张卡的第三个效果，跟主动、应对共用一套序号。
    ordinal: str = ""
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
    #: 作者写好的成句正文。非空时代替 `effects` 展开——逐行列表读起来像代码，
    #: 而嵌套三层条件（遍历 → 有无蓄势 → 分段倍率）压成句子只有人写得对。
    sentence: str = ""
    #: 极版（主动技能节点上标「极」）。
    extreme: bool = False
