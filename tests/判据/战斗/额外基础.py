"""判据 战斗-158｜额外基础

域：战斗 / 属性
规则来源：状态.属性是战斗内额外基础，百分比之后加，不吃基础百分比
判什么：额外基础不被 derived_percentages 放大；速度额外基础也不被速度百分比放大
不判什么：不判具体数值平衡
覆盖：game/core/combat/models.py
反例：速度 buff 被兵势/血脉百分比重复放大
"""
from game.core.combat.models import Fighter, StatusState

COVERS = ("game/core/combat/models.py",)
ALWAYS = False


def _status(attributes):
    return StatusState.from_dict({"名称": "测试额外基础", "属性": attributes})


def test_extra_base_is_added_after_percentage() -> None:
    fighter = Fighter(
        id="extra-base",
        name="额外基础",
        attributes={"力量": 20.0},
        health=100.0,
        spirit=100.0,
        growth_base={"力量": 10.0},
        derived_percentages={"力量": 50.0},
    )
    fighter.statuses.append(_status({"力量": 5.0}))
    # 20 基础（创建+成长）+ 10 成长 × 0.5 + 5 额外 = 30；不是 (20+5)×1.5
    assert fighter.value("力量") == 30.0


def test_speed_extra_base_is_added_after_percentage() -> None:
    fighter = Fighter(
        id="extra-speed",
        name="额外速度",
        attributes={"速度": 100.0},
        health=100.0,
        spirit=100.0,
        derived_percentages={"速度": 20.0},
    )
    fighter.statuses.append(_status({"速度": 10.0}))
    assert fighter.value("速度") == 130.0
