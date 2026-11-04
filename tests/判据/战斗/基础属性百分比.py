"""判据 战斗-成长百分比公式｜六项基础属性的百分比基数

域：战斗
规则来源：基础属性设计（速度乘基础值；血气/神魂/精神/攻击/防御乘等级成长；非基础属性按百分点直接加）
判什么：血气/神魂/精神/攻击/防御各乘自己的等级成长；速度只乘基础值；固定值不参与百分比；血/魂不再乘基础值。
不判什么：不判具体技能数值、不判意境百分比上限。
覆盖：见 COVERS。
反例：把所有百分比合成一个总放大器，血气/神魂直接乘基础值。
"""
from game.core.character.service import (
    _apply_growth_percentages,
    _apply_speed_percentage,
)

COVERS = (
    "game/core/character/",
    "data/角色/规则/成长/",
    "tests/判据/战斗/战斗入口.py",
)
ALWAYS = False


def test_five_base_attributes_use_their_own_level_growth() -> None:
    attributes = {
        "血气上限": 100.0,
        "神魂上限": 100.0,
        "精神上限": 100.0,
        "攻击": 10.0,
        "防御": 10.0,
    }
    raw_growth = {
        "血气上限": 10.0,
        "神魂上限": 10.0,
        "精神上限": 5.0,
        "攻击": 2.0,
        "防御": 2.0,
    }
    percentages = {
        "血气上限": 0.5,
        "神魂上限": 0.25,
        "精神上限": 1.0,
        "攻击": 0.5,
        "防御": 0.25,
    }
    growth_base = _apply_growth_percentages(attributes, raw_growth, percentages)

    # 成长基数各自放大：10×1.5、10×1.25、5×2、2×1.5、2×1.25。
    assert growth_base == {
        "血气上限": 15.0,
        "神魂上限": 12.5,
        "精神上限": 10.0,
        "攻击": 3.0,
        "防御": 2.5,
    }
    # 百分比增量只进成长部分，不进基础值以外的地方。
    assert attributes == {
        "血气上限": 105.0,
        "神魂上限": 102.5,
        "精神上限": 105.0,
        "攻击": 11.0,
        "防御": 10.5,
    }


def test_speed_percent_multiplies_base_but_not_fixed() -> None:
    attributes = {"速度": 120.0}
    _apply_speed_percentage(attributes, 100.0, 0.5)
    # 100×1.5 + 固定 20 = 170；不是 120×1.5=180。
    assert attributes["速度"] == 170.0


def test_health_and_soul_are_not_direct_base_percentages() -> None:
    attributes = {"血气上限": 100.0, "神魂上限": 100.0}
    raw_growth = {"血气上限": 10.0, "神魂上限": 10.0}
    _apply_growth_percentages(
        attributes,
        raw_growth,
        {"血气上限": 0.5, "神魂上限": 0.5},
    )
    assert attributes["血气上限"] == 105.0
    assert attributes["神魂上限"] == 105.0
