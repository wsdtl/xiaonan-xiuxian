"""常驻基础计算：持久事实层与战斗装载层之间唯一的合算入口。

双份来源：本注释 + 文档/架构/槽与派生边界.md、文档/设计/角色与成长.md 第八节。
任何公式变更必须同时改代码注释和文档，不允许只改一边。

边界：
- creation：创建初始值，只加一次，不吃基础百分比。
- level_growth：升级成长。
- breakthrough：突破永久属性。
- bloodline_fixed：血脉固定属性。
- technique_fixed：已装备功法的固定属性加成。
- extra：战斗内技能额外基础，必须在百分比之后加，不吃百分比。

成长值：
    level_growth + breakthrough + bloodline_fixed + technique_fixed

常驻基础：
    creation + 成长值

公式入口统一调用 attribute_pipeline.final_base_attribute。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from collections.abc import Mapping

from plugins.xiuxian.game.core.data import fixed_attribute_bonus

from .attribute_pipeline import AttributeParts, final_base_attribute


def technique_fixed_bonus(
    card: Mapping[str, object], multiplier: float
) -> dict[str, float]:
    """解析单张功法的固定属性加成，逐项乘倍率后累加返回。

    角色 / 道侣 / 敌人 / 周本 Boss 各自都有一份「遍历功法效果、挑出
    `能力 == 固定属性加成` 的节点、把 `属性` 逐项累加」的循环，口径本应
    一致，却因倍率来源不同而散成四份。解析本体收口到
    `data.fixed_attribute_bonus`；本函数是它的「功法卡」薄包装——从卡里
    取出 `效果` 数组后交给它，倍率由调用方按各自品级口径算好传入（都是品级
    能力倍率，只是取 grade 的方式不同）。

    返回新 `dict`，不改入参；同一张卡内同名属性累加。
    """

    return fixed_attribute_bonus(card.get("效果", ()), multiplier)


@dataclass(frozen=True)
class StandingBaseSources:
    """常驻基础的来源；全部是直接相加的固定值。"""

    creation: Mapping[str, float] = field(default_factory=dict)
    level_growth: Mapping[str, float] = field(default_factory=dict)
    breakthrough: Mapping[str, float] = field(default_factory=dict)
    bloodline_fixed: Mapping[str, float] = field(default_factory=dict)
    technique_fixed: Mapping[str, float] = field(default_factory=dict)

    def growth_value(self) -> dict[str, float]:
        """成长值 = 升级 + 突破 + 血脉固定 + 功法固定。

        这四部分都属于成长值，基础百分比会乘它们，但不会乘创建值。
        """

        result: dict[str, float] = {}
        for source in (
            self.level_growth,
            self.breakthrough,
            self.bloodline_fixed,
            self.technique_fixed,
        ):
            for name, value in source.items():
                result[str(name)] = result.get(str(name), 0.0) + float(value)
        return result

    def standing_base(self) -> dict[str, float]:
        """常驻基础 = 创建初始值 + 成长值。"""

        growth = self.growth_value()
        creation = dict(self.creation)
        result = {str(name): float(value) for name, value in creation.items()}
        for name, value in growth.items():
            result[name] = result.get(name, 0.0) + float(value)
        return result

    def growth_base_for_percentage(self) -> dict[str, float]:
        """基础百分比唯一允许乘的基数。"""

        return self.growth_value()

    def final_base(
        self, percentages: Mapping[str, float] | None = None
    ) -> dict[str, float]:
        """返回常驻基础经过基础百分比后的值，不包含技能额外基础。

        只结算成长项（`修士修炼.等级成长.每级` 的键）：基础百分比乘成长值；
        速度走 `final_speed`，不在这条公式里。
        """

        percentages = percentages or {}
        creation = dict(self.creation)
        growth = self.growth_value()
        result: dict[str, float] = {}
        for name in self.level_growth:
            if name not in creation and name not in growth:
                continue
            result[name] = final_base_attribute(
                name,
                AttributeParts(
                    creation=float(creation.get(name, 0.0)),
                    growth=float(growth.get(name, 0.0)),
                    extra=0.0,
                ),
                float(percentages.get(name, 0.0)),
            )
        return result
