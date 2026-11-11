"""判据 战斗-155｜属性管线

域：战斗 / 属性
规则来源：创建、成长、额外基础、百分比、派生、增减伤分层
判什么：只有成长值吃基础百分比；速度乘基础速度；技能额外基础不吃百分比；增伤相加只乘一次
不判什么：不判具体数值平衡
覆盖：game/core/combat/attribute_pipeline.py
反例：创建值被百分比放大、技能额外基础被百分比放大、增伤连乘
"""
from game.core.combat.attribute_pipeline import (
    AttributeParts,
    awaken_percentage,
    damage_after_bonus,
    final_base_attribute,
    final_nonbase,
    final_speed,
    total_damage_bonus,
)

COVERS = ("game/core/combat/attribute_pipeline.py",)
ALWAYS = False


def test_creation_does_not_eat_base_percentage() -> None:
    parts = AttributeParts(creation=10.0, growth=20.0, extra=0.0)
    assert final_base_attribute("力量", parts, 50.0) == 40.0


def test_skill_extra_base_is_added_after_percentage() -> None:
    parts = AttributeParts(creation=10.0, growth=20.0, extra=5.0)
    assert final_base_attribute("力量", parts, 50.0) == 45.0


def test_speed_is_the_base_speed_exception() -> None:
    assert final_speed(100.0, 20.0, 10.0) == 130.0


def test_nonbase_only_accepts_percentage_points() -> None:
    assert final_nonbase(0.0, 12.0) == 12.0


def test_awakening_only_amplifies_awakenable_percent() -> None:
    assert awaken_percentage(10.0, 5.0, 2.0) == 15.0


def test_damage_bonuses_are_added_not_multiplied() -> None:
    total = total_damage_bonus({"功法": 20.0, "器律": 30.0})
    assert total == 0.5
    assert damage_after_bonus(100.0, total, 10.0) == 140.0
