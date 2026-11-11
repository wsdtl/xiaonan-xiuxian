"""判据 战斗-156｜常驻基础

域：战斗 / 属性
规则来源：创建、升级、突破、血脉固定、功法固定组成常驻基础
判什么：成长值包含四部分；创建不吃百分比；技能额外基础不在常驻基础里
不判什么：不判具体数值平衡
覆盖：game/core/combat/standing_base.py
反例：创建值被百分比放大，或突破/血脉固定/功法固定没进成长值
"""
from game.core.combat.standing_base import StandingBaseSources

COVERS = ("game/core/combat/standing_base.py",)
ALWAYS = False


def test_growth_value_contains_four_sources() -> None:
    sources = StandingBaseSources(
        creation={"力量": 10},
        level_growth={"力量": 20},
        breakthrough={"力量": 5},
        bloodline_fixed={"力量": 3},
        technique_fixed={"力量": 2},
    )
    assert sources.growth_value()["力量"] == 30
    assert sources.standing_base()["力量"] == 40


def test_creation_is_not_multiplied_by_base_percentage() -> None:
    sources = StandingBaseSources(
        creation={"力量": 10},
        level_growth={"力量": 20},
        breakthrough={"力量": 5},
        bloodline_fixed={"力量": 3},
        technique_fixed={"力量": 2},
    )
    assert sources.final_base({"力量": 50})["力量"] == 55
