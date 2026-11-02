"""物品资料、定义与使用效果渲染。"""

from __future__ import annotations

from game.features.chakan_wupin import ItemDetail

from collections.abc import Mapping, Sequence
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SectionInput:
    """领域详情行的输入：本领域字段 + 关联定义 + 玩法层现算好的规则正文。

    三样只有一部分领域用得上；收成一个输入对象后，每个构造器只声明自己真正会读的
    那一个，派发也只需传一个实参。
    """

    fields: Mapping[str, object]
    related: Mapping[str, object]
    rendered: tuple[str, ...]
    #: 敌人条目页的遮罩词，由玩法层从展示数据集取出后交进来。
    mask: str


from .utils import (
    _display_number,
    _number,
    _plain_value,
    _related_name,
    _signed,
)


def _description(detail: ItemDetail) -> str:
    """返回实体自己的公开说明；不从说明文本中截断或推断规则。"""

    return detail.description


def _player_description(detail: ItemDetail) -> str:
    """返回短引言；构筑的数值与处理顺序统一由下方节点说明。"""

    description = _normalize_brackets(_description(detail).strip())
    if detail.section == "丹药":
        effect = detail.fields.get("使用效果")
        if isinstance(effect, Mapping):
            kind = str(effect.get("类型") or "")
            if kind == "恢复血气":
                description = re.sub(
                    r"，恢复血气上限的[^。]+。", "。", description, count=1
                )
            elif kind == "境界突破":
                description = re.sub(r"，永久增[^。]+。", "。", description, count=1)
            elif kind == "寄存战丹":
                description = re.split(r"\s+触发：", description, maxsplit=1)[0].rstrip()
        description = description.replace(" 触发：", "\n触发：", 1)
        description = description.replace(
            "；丹成而药意犹存", "；\n丹成而药意犹存", 1
        )
    if detail.section == "种族":
        description = description.replace("；同伴", "；\n同伴", 1)
    if detail.section == "阵法":
        description = description.replace("《道德经》", "\n《道德经》", 1)
        description = description.replace(" 检测", "\n检测", 1)
    if detail.section == "敌人":
        race = str(detail.fields.get("种族") or "").strip()
        if race:
            description = re.sub(
                rf"^{re.escape(race)}人也[，,]\s*", "", description
            )
        return description
    if detail.section not in {"功法", "真意", "气机", "器律"}:
        return description
    if not description:
        return ""

    # 内容 JSON 中的说明可能沿用“类别[名称]：五行根基……”的卡头，
    # 查看页已经有实体标题和五行栏，因此只留下真正的引言。
    prefix = rf"^(?:功法|真意|气机|器律)\[{re.escape(detail.name)}\][：:]\s*"
    description = re.sub(prefix, "", description)
    description = re.sub(r"^五行根基为[^。；]+。\s*", "", description)

    # 器律的说明同时承担目录简介和完整规则记录；查看页的器纹区已经
    # 展开了真实能力树，因此这里只保留器律引言，避免同一效果占两遍版面。
    if detail.section == "器律" and "。" in description:
        description = description.split("。", 1)[0].strip() + "。"

    # 主动、被动、常驻和计量结算的完整效果由“法门”结构化展示。
    cut = re.search(r"(?:主动|被动|常驻|闭环结算)(?:[，,:：]|\[)", description)
    if cut:
        description = description[: cut.start()].rstrip("。；： ") + "。"
    return description.strip("。 ") + ("。" if description.strip("。 ") else "")


def _build_description_lines(detail: ItemDetail, rendered: tuple[str, ...] = ()) -> tuple[str, ...]:
    """构筑查看正文 = 卡头（人工写）+ 规则正文（由能力树现算）。

    `说明` 只保存卡头风味简介。规则正文由玩法层从卡片自己的能力树渲染好传进来
    （渲染器是战斗核心的公共能力，命令层不导入核心服务），所以正文和 JSON 不可能
    对不上——以前 `说明` 里另存一份正文，漂移过两次（引用了卡里不存在的专名、
    留下「按 JSON 能力执行」占位残句）。
    """

    fields = detail.fields
    lines: list[str] = []
    attributes = fields.get("属性构成")
    if isinstance(attributes, Mapping):
        lines.append(
            "五行根基："
            + " · ".join(f"{key}{value}%" for key, value in attributes.items())
        )
    if detail.section == "器律":
        for key in ("器阶",):
            if key in fields:
                lines.append(f"{key}：{fields[key]}")

    # 卡头里重复了标题与五行；展示层已经单独显示，这里只留风味引言。
    description = _normalize_brackets(detail.description.strip())
    prefix = rf"^(?:功法|真意|气机|器律)\[{re.escape(detail.name)}\][：:]\s*"
    description = re.sub(prefix, "", description, count=1)
    description = re.sub(r"^五行根基为[^。；]+。\s*", "", description, count=1)
    body = description.splitlines()
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    lines.extend(body)

    lines.extend(rendered)
    return tuple(lines)


def _normalize_brackets(value: str) -> str:
    """展示正文统一使用半角方括号；不改动 Markdown 链接语法。"""

    return (
        value.replace("【", "[")
        .replace("】", "]")
        .replace("「", "[")
        .replace("」", "]")
        .replace("『", "[")
        .replace("』", "]")
        .replace("“", "[")
        .replace("”", "]")
    )


def _effect_lines(value: object, prefix: str = "") -> tuple[str, ...]:
    if isinstance(value, Mapping):
        lines: list[str] = []
        for key, raw in value.items():
            label = f"{prefix}·{key}" if prefix else str(key)
            if isinstance(raw, Mapping):
                lines.extend(_effect_lines(raw, label))
            elif isinstance(raw, (list, tuple)):
                lines.append(f"{label}：{'、'.join(map(str, raw))}")
            else:
                lines.append(f"{label}：{raw}")
        return tuple(lines)
    return (f"{prefix}：{value}" if prefix else str(value),)


def _definition_lines(
    section: str,
    source: SectionInput,
) -> tuple[str, ...]:
    """把 JSON 结构压成玩家能读懂的定义摘要，禁止泄露 mappingproxy。

    `rendered` 是玩法层按能力树现算好的规则正文（丹药、战场环境、伤势会用到）；
    命令层不自己渲染，也不导入核心服务。

    每个领域一个构造函数（见 `_SECTION_LINES`），本函数只做派发。此前这里是一条
    130 行、68 个分支的 if 链：分支数看着高，但它们全是各领域的字段解析，彼此
    独立——加一个领域就要在这条链中间插一段。派发表让「一个领域一段」和
    「哪些领域已接管」都直接看得出来。
    """

    handler = _SECTION_LINES.get(section)
    if handler is not None:
        lines = handler(source)
        if lines is not None:
            return lines
    return _generic_lines(source.fields)


def _daolv_lines(
    source: SectionInput,
) -> tuple[str, ...]:
    """道侣：性别、身份、结交偏好与本命武器。"""

    lines = []
    if "性别" in source.fields:
        lines.append(f"性别：{source.fields['性别']}")
    identity = source.fields.get("身份")
    if isinstance(identity, Mapping):
        title = identity.get("称号")
        if title:
            lines.append(f"身份：{title}")
    relationship = source.fields.get("结交")
    if isinstance(relationship, Mapping):
        pools = relationship.get("灵植池")
        if isinstance(pools, Sequence) and not isinstance(pools, (str, bytes)):
            lines.append(
                "偏好："
                + "、".join(
                    str(pool).removeprefix("灵植-") + "灵植" for pool in pools
                )
            )
        reward = relationship.get("圆满回礼")
        if isinstance(reward, Mapping):
            #: 数量为 1 或缺省就不印「× 1」——那是中性倍率，等于零信息（判据：没有中性倍率）。
            reward_quantity = reward.get("数量")
            reward_suffix = (
                f" × {reward_quantity}" if reward_quantity not in (None, 1) else ""
            )
            lines.append(f"圆满回礼：达成圆满后可得专属回礼{reward_suffix}")
    weapon = source.fields.get("本命武器")
    if isinstance(weapon, Mapping) and weapon.get("名称"):
        lines.append(f"本命武器：{weapon['名称']}")
    return tuple(lines)


def _innate_treasure_lines(
    source: SectionInput,
) -> tuple[str, ...]:
    """先天灵宝：权柄与规则介入的节点。"""

    lines = []
    if "权柄" in source.fields:
        lines.append(f"权柄：{source.fields['权柄']}")
    intervention = source.fields.get("规则介入")
    if isinstance(intervention, Mapping):
        node = intervention.get("节点", "触发时")
        ability = intervention.get("能力", "产生作用")
        quantity = intervention.get("数量")
        suffix = f" · {quantity}份" if quantity is not None else ""
        lines.append(f"作用：{node}时，{ability}{suffix}")
    return tuple(lines)


def _rendered_only(
    source: SectionInput,
) -> tuple[str, ...]:
    """正文全部由能力树现算，这里只做转交（丹药、战场环境）。

    战场环境是多阶段并列：在 ② 起的每个阶段前留一行空行，避免几段粘在一起。
    """

    lines: list[str] = []
    for line in source.rendered:
        if line[:1] in "②③④⑤⑥⑦⑧⑨⑩" and lines:
            lines.append(" ")
        lines.append(line)
    return tuple(lines)


def _base_item_lines(
    source: SectionInput,
) -> tuple[str, ...] | None:
    """基础物品：有 `使用效果` 就按用途展开；没有则返回 `None` 交回字段平铺。"""

    effect = source.fields.get("使用效果")
    if isinstance(effect, Mapping):
        return _item_effect_lines(effect, source.related)
    return None


def _formation_lines(
    source: SectionInput,
) -> tuple[str, ...]:
    """阵法：监测项、核心与可炼品级。"""

    lines = []
    if "宏观监测" in source.fields:
        lines.append("监测：" + "、".join(map(str, source.fields["宏观监测"])))
    if "阵法核心" in source.fields:
        lines.append(f"核心：{source.fields['阵法核心']}")
    grades = source.fields.get("品级")
    if isinstance(grades, Sequence) and not isinstance(grades, (str, bytes)):
        names = [
            str(grade.get("品级")) for grade in grades if isinstance(grade, Mapping)
        ]
        if names:
            lines.append("可炼品级：" + " · ".join(names))
    return tuple(lines)


def _injury_lines(
    source: SectionInput,
) -> tuple[str, ...]:
    """伤势：来源、影响、叠加与疗伤，接上 `战斗状态` 里的时序规则。"""

    lines = []
    if "来源类别" in source.fields:
        lines.append(f"来源：{source.fields['来源类别']}")
    rendered = [line for line in source.rendered if line.strip()]
    if rendered:
        # 状态本身、属性与层数上限由「添加状态」原子能力一起成句；
        # 这里只加展示标签，不再手搓第二套状态模板。
        lines.extend(f"效果：{line}" for line in rendered)
    else:
        state = source.fields.get("战斗状态")
        if isinstance(state, Mapping):
            details = [str(state.get("类别") or "")]
            remaining = state.get("剩余行动")
            if remaining is not None:
                details.append(f"持续{remaining}次行动")
            attributes = state.get("属性")
            if isinstance(attributes, Mapping) and attributes:
                details.append(
                    "、".join(
                        f"{name}{float(value):+g}"
                        for name, value in attributes.items()
                    )
                )
            limits = state.get("行动限制")
            if (
                isinstance(limits, Sequence)
                and not isinstance(limits, (str, bytes))
                and limits
            ):
                details.append("禁用" + "、".join(map(str, limits)))
            lines.append("效果：" + " · ".join(item for item in details if item))
        stacking = source.fields.get("叠加")
        if isinstance(stacking, Mapping) and "层数上限" in stacking:
            lines.append(f"叠加：最多{stacking['层数上限']}层")
    treatment = source.fields.get("治疗")
    if isinstance(treatment, Mapping) and "每层所需轮数" in treatment:
        lines.append(f"疗伤：每层需要闭关{treatment['每层所需轮数']}轮")
    return tuple(lines)


def _medicine_lines(
    source: SectionInput,
) -> tuple[str, ...]:
    """丹药：成品效果与材料清单都在丹药实体里，一处读全。"""

    return tuple(source.rendered)


def _realm_lines(
    source: SectionInput,
) -> tuple[str, ...]:
    """境界：等级区间与下一境界。"""

    lines = []
    if "等级下限" in source.fields and "等级上限" in source.fields:
        lines.append(f"等级：{source.fields['等级下限']}至{source.fields['等级上限']}级")
    next_realm = _related_name(source.fields.get("下一境界"), source.related)
    lines.append(f"下一境界：{next_realm}" if next_realm else "已至当前修行尽头")
    return tuple(lines)


def _person_state_lines(
    source: SectionInput,
) -> tuple[str, ...]:
    """人物状态：可转入的相邻状态与附近可见。"""

    transitions = source.fields.get("可转入")
    lines = []
    if isinstance(transitions, Sequence) and not isinstance(
        transitions, (str, bytes)
    ):
        names = [_related_name(value, source.related) for value in transitions]
        lines.append("可转入：" + "、".join(name for name in names if name))
    if "附近公开" in source.fields:
        lines.append("附近可见：" + ("是" if source.fields["附近公开"] else "否"))
    return tuple(lines)


def _generic_lines(fields: Mapping[str, object]) -> tuple[str, ...]:
    """没登记领域的兜底：按字段平铺，嵌套对象缩进一层。"""

    lines = []
    for key, value in fields.items():
        if isinstance(value, Mapping):
            lines.extend(_effect_lines(value, key))
        elif isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            lines.append(f"{key}：{'、'.join(map(str, value))}")
        else:
            lines.append(f"{key}：{value}")
    return tuple(lines)


def _race_lines(source: SectionInput) -> tuple[str, ...]:
    """种族：寿元系数；天生规则已取消。"""

    lines = []
    life = source.fields.get("寿元系数")
    if life is not None:
        lines.append(f"寿元系数：×{_display_number(life)}")
    rules = source.fields.get("天生规则")
    if isinstance(rules, Sequence) and not isinstance(rules, (str, bytes)):
        for rule in rules:
            if isinstance(rule, Mapping):
                name = str(rule.get("名称") or "").strip()
                if name:
                    lines.append(f"•{name}")
    return tuple(lines) if lines else None


def _build_lines(source: SectionInput) -> tuple[str, ...]:
    """构筑模板：六张卡与建议种族。"""

    lines = []
    for category in ("功法", "真意", "气机"):
        values = source.fields.get(category)
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
            continue
        names = [_related_name(value, source.related) for value in values]
        names = [name for name in names if name]
        if names:
            lines.append(f"{category}（{len(names)}）：" + "、".join(names))
    race = _related_name(source.fields.get("建议种族"), source.related)
    if race:
        lines.append(f"建议种族：{race}")
    return tuple(lines) if lines else None


def _bloodline_lines(source: SectionInput) -> tuple[str, ...]:
    """血脉：生效判断、形态/负面、可觉醒与能力效果。"""

    lines = []
    judge = source.fields.get("判定")
    if judge:
        lines.append(f"生效判断：{judge}")
    else:
        conditions = source.fields.get("条件")
        if isinstance(conditions, Sequence) and not isinstance(conditions, (str, bytes)):
            parts = []
            for row in conditions:
                if not isinstance(row, Mapping):
                    continue
                group = row.get("组")
                low = row.get("下限")
                high = row.get("上限")
                if low is None and high is None:
                    continue
                label = f"G{group}" if group is not None else "条件"
                parts.append(f"{label}：{low}~{high}")
            if parts:
                lines.append("生效判断：" + "；".join(parts))
    for key in ("形态", "负面"):
        value = source.fields.get(key)
        if value:
            lines.append(f"{key}：{value}")
    if "能觉醒" in source.fields:
        lines.append("可觉醒：" + ("是" if source.fields["能觉醒"] else "否"))
    for line in source.rendered:
        if line.startswith("契合："):
            line = "效果：" + line.removeprefix("契合：")
        lines.append(line)
    return tuple(lines) if lines else None


def _yijing_lines(source: SectionInput) -> tuple[str, ...]:
    """意境：定位、主项轴、输出途径、逐阶增幅、七到九质变监听与九阶戒律。

    `载体.增幅` 给每阶数值，`质变监听` 由战斗渲染器出完整原子能力正文；
    这两块都不是给人看的花名，不能省。
    """

    fields = source.fields
    lines = []
    for label in ("定位", "主项轴", "倾向来源", "输出途径"):
        value = fields.get(label)
        if value:
            lines.append(f"{label}：{value}")
    carrier = fields.get("载体")
    if isinstance(carrier, Mapping):
        amplification = carrier.get("增幅")
        if isinstance(amplification, Mapping):
            base = amplification.get("基准")
            if isinstance(base, Mapping) and base:
                lines.append(
                    "基准：" + "、".join(f"{key}{value}" for key, value in base.items())
                )
            per_tier = amplification.get("每阶")
            if isinstance(per_tier, Mapping) and per_tier:
                parts = []
                for name, row in per_tier.items():
                    if not isinstance(row, Mapping):
                        continue
                    value = row.get("数值")
                    if value is None:
                        continue
                    unit = "%" if row.get("口径") == "百分比" else ""
                    parts.append(f"{name}+{value}{unit}")
                if parts:
                    lines.append("每阶增幅：" + "、".join(parts))
    main = str(fields.get("主项轴") or "意境")
    # 1 阶只交代主项轴；2–6 阶不写「再增强一档」这种无数据摘要。
    # 每阶实际数值由上面的「每阶增幅」逐项列出，7–9 阶再由质变监听补全。
    lines.append(f"1阶：初入此境，{main}。")
    tiers = fields.get("质变")
    if isinstance(tiers, Mapping):
        for tier in ("7", "8", "9"):
            text = tiers.get(tier)
            if text:
                lines.append(f"{tier}阶：{text}")
    if source.rendered:
        lines.append(" ")
        lines.extend(source.rendered)
    law = fields.get("戒律")
    if isinstance(law, Mapping):
        limits = "、".join(str(value) for value in (law.get("行动限制") or ()))
        note = str(law.get("说明") or "")
        if limits:
            lines.append("九阶戒律：" + limits + (f"（{note}）" if note else ""))
    return tuple(lines) if lines else None


#: 敌人条目页的遮罩词。配置里没有的（种族／性别／器律）是生成期按实例编号抽的，
#: 显示真值就是撒谎，所以遮住——这不是藏信息，是唯一诚实的写法。
#: 待办：按委托方「文案来自展示数据集」的口径，迁到 `data/角色/展示/文本.json`。


def _enemy_lines(source: SectionInput) -> tuple[str, ...]:
    """敌人条目页：境界、种族、完整构筑与掉落范围。"""

    fields = source.fields
    lines: list[str] = []
    race = str(fields.get("种族") or "").strip()
    if race:
        lines.append(f"种族：{race}")
    lines.append("性别：生成时随机")
    stage = str(fields.get("境界") or "").strip()
    if stage:
        lines.append(f"境界：{stage}")
    level = fields.get("等级")
    if isinstance(level, Sequence) and not isinstance(level, str) and len(level) == 2:
        lines.append(f"等级：{level[0]} ~ {level[1]}")
    swing = fields.get("实力波动")
    if isinstance(swing, Mapping):
        attributes = swing.get("属性")
        multiplier = swing.get("倍率")
        if isinstance(attributes, Sequence) and isinstance(multiplier, Sequence) and len(multiplier) == 2 and not isinstance(multiplier, str):
            lines.append(
                "实力波动："
                + "、".join(str(item) for item in attributes)
                + f"　{multiplier[0]}% ~ {multiplier[1]}%"
            )
    for label, key in (("灵石", "掉落"), ("人物经验", "交锋所得")):
        block = fields.get(key)
        if isinstance(block, Mapping):
            span = block.get(label)
            if isinstance(span, Sequence) and not isinstance(span, str) and len(span) == 2:
                lines.append(f"{label}：{span[0]} ~ {span[1]}")
    weapon = fields.get("本命武器")
    if isinstance(weapon, Mapping):
        lines.append(
            f"本命武器：{weapon.get('名称')}（攻击 {weapon.get('攻击')}）"
        )
    build_id = str(fields.get("构筑") or "").strip()
    build_detail = source.related.get(build_id)
    build = getattr(build_detail, "fields", None)
    if isinstance(build, Mapping):
        lines.append(f"构筑：{getattr(build_detail, 'name', '')}")
        for category in ("功法", "真意", "气机"):
            values = build.get(category)
            if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
                continue
            names = [_related_name(value, source.related) for value in values]
            names = [name for name in names if name]
            if names:
                lines.append(f"{category}（{len(names)}）：" + "、".join(names))
        suggested = _related_name(build.get("建议种族"), source.related)
        if suggested:
            lines.append(f"建议种族：{suggested}")
    return tuple(lines) if lines else None

#: 领域 → 自己的详情行构造。返回 `None` 表示不接管，交给 `_generic_lines` 兜底。
_SECTION_LINES = {
    "意境": _yijing_lines,
    "道侣": _daolv_lines,
    "先天灵宝": _innate_treasure_lines,
    "丹药": _medicine_lines,
    "基础物品": _base_item_lines,
    "阵法": _formation_lines,
    "伤势": _injury_lines,
    "战场环境": _rendered_only,
    "境界": _realm_lines,
    "人物状态": _person_state_lines,
    "敌人": _enemy_lines,
    "种族": _race_lines,
    "构筑": _build_lines,
    "血脉": _bloodline_lines,
}
def _previous_realm_name(target: object, related: Mapping[str, object]) -> str:
    """找出「下一境界」指向目标的那个境界名——境界链单向，只能反查。"""

    key = str(target or "").strip()
    if not key:
        return ""
    for one in related.values():
        fields = getattr(one, "fields", None)
        if isinstance(fields, Mapping) and str(fields.get("下一境界") or "") == key:
            return str(getattr(one, "name", "") or "")
    return ""


def _item_effect_lines(
    effect: Mapping[str, object], related: Mapping[str, object]
) -> tuple[str, ...]:
    kind = str(effect.get("类型") or "使用后生效")
    purpose = {
        "恢复精神": "服用后恢复精神",
        "恢复血气": "服用后恢复血气",
        "寄存战丹": "服用后备入战丹位，仅下一场正式战斗生效",
        "境界突破": "用于境界突破",
        "构筑重做": "重塑当前同行道侣的修行构筑",
        "突破补正": "补正人物或当前同行道侣的突破所得",
        "护持道契": "在铜雀台夺元时护持道契",
        "转变性别": "改变人物性别",
    "转变种族": "改变人物种族",
    "重铸灵根": "重掷五行根性",
    }.get(kind, kind)
    lines = [f"用途：{purpose}"]
    if "恢复百分比" in effect:
        lines.append(f"恢复：{effect['恢复百分比']}%")
    target_realm = _related_name(effect.get("目标境界"), related)
    if target_realm:
        # 境界链单向，来源要反查：谁写了「下一境界」指到目标，谁就是这一段。
        source_realm = _previous_realm_name(effect.get("目标境界"), related)
        if source_realm:
            lines.append(f"境界突破：{source_realm} → {target_realm}")
        else:
            lines.append(f"可突破至：{target_realm}")
    permanent = effect.get("永久属性")
    if isinstance(permanent, Mapping) and permanent:
        lines.append(
            "永久增益："
            + "、".join(
                f"{key}{_signed('增加' if _number(value) >= 0 else '减少', _display_number(abs(_number(value))))}"
                for key, value in permanent.items()
            )
        )
    battle_state = effect.get("战前状态")
    if isinstance(battle_state, Mapping):
        state_name = str(battle_state.get("名称") or "战丹药力")
        attributes = battle_state.get("属性")
        changes = ""
        if isinstance(attributes, Mapping) and attributes:
            changes = "：" + "、".join(
                f"{key}{_signed('增加' if _number(value) >= 0 else '减少', _display_number(abs(_number(value))))}"
                for key, value in attributes.items()
            )
        lines.append(f"战前生效：获得“{state_name}”{changes}，持续整场战斗")
    handled = {"类型", "恢复百分比", "目标境界", "永久属性", "战前状态", "监听"}
    labels = {
        "目标角色": "适用对象",
        "目标构筑": "重塑构筑",
        "候选来源": "重塑来源",
        "保持装配数量": "保持原有槽位数量",
        "补正来源": "补正来源",
        "选择数量": "选择数量",
        "只限纯突破节点": "仅限纯属性突破",
        "允许重复补正": "允许重复补正",
    }
    for key, value in effect.items():
        if key in handled:
            continue
        lines.append(f"{labels.get(str(key), str(key))}：{_plain_value(value)}")
    return tuple(lines)
