"""战斗属性管线：槽装载后的唯一基础值/百分比/派生入口。

边界（双份来源：本文档注释 + 文档/设计/角色与成长.md 第八节，必须交叉核对）：
1. 创建初始值只加一次，不参与基础百分比。
2. 成长值 = 升级成长 + 突破永久 + 血脉固定 + 功法固定。
3. 基础百分比只乘成长值；速度是唯一例外，乘基础速度。
4. 技能效果提供的额外基础值在百分比之后相加，永远不吃百分比。
5. 非基础属性只吃百分比点，不存在固定非基础值。
6. 攻击、神识只能由力量派生，不能直接写百分比。
7. 伤害加成全部相加后只乘一次，伤害减免作为独立百分比倍率。

计算顺序：
    创建 + 成长 -> 成长百分比 -> 额外基础 -> 派生 -> 增减伤
"""

from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Mapping

BASE_ATTRIBUTES = ("力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御")
SPEED = "速度"


@dataclass(frozen=True)
class AttributeParts:
    """一类属性的三层来源。"""

    creation: float = 0.0
    growth: float = 0.0
    extra: float = 0.0


@dataclass(frozen=True)
class PercentageParts:
    """百分比来源；按属性分别汇总，不能混层。"""

    base: Mapping[str, float] = field(default_factory=dict)
    speed: float = 0.0
    nonbase: Mapping[str, float] = field(default_factory=dict)


def final_base_attribute(name: str, parts: AttributeParts, percentage: float) -> float:
    """基础属性最终值。

    公式：
        creation + growth * (1 + percentage / 100) + extra
    extra 是技能临时加的基础，必须最后加，不能吃 percentage。
    """

    return (
        float(parts.creation)
        + float(parts.growth) * (1.0 + float(percentage) / 100.0)
        + float(parts.extra)
    )


def final_speed(base_speed: float, percentage: float, extra: float = 0.0) -> float:
    """速度最终值。

    公式：
        base_speed * (1 + percentage / 100) + extra
    速度是基础百分比的唯一例外：乘基础速度，不乘成长值。
    """

    return float(base_speed) * (1.0 + float(percentage) / 100.0) + float(extra)


def final_nonbase(base_value: float, percentage_points: float) -> float:
    """非基础属性最终值。

    公式：
        base_value + percentage_points
    非基础只有百分比点，不存在固定非基础值。
    """

    return float(base_value) + float(percentage_points)


def awaken_percentage(base_percent: float, awaken_percent: float, multiplier: float) -> float:
    """血脉觉醒后的百分比。

    公式：
        base_percent + awaken_percent * (multiplier - 1)
    只放大可觉醒的那一份百分比，不放大固定值、创建值和技能额外基础。
    """

    return float(base_percent) + float(awaken_percent) * (float(multiplier) - 1.0)


def total_damage_bonus(percentages: Mapping[str, float] | float) -> float:
    """全部增伤相加，返回小数形式。

    传映射时把所有来源相加；绝不逐来源连乘。
    """

    if isinstance(percentages, Mapping):
        return sum(float(value) for value in percentages.values()) / 100.0
    return float(percentages) / 100.0


def damage_after_bonus(base_damage: float, total_bonus: float, reduction: float = 0.0) -> float:
    """基础伤害经过增减伤。

    公式：
        base_damage * (1 + total_bonus) * (1 - reduction)
    总增伤只乘一次；减免以小数比率独立相乘，不混入增伤总和。
    """

    return float(base_damage) * (1.0 + float(total_bonus)) * (1.0 - float(reduction))
