"""判据 战斗-145｜固定战斗规则

域：战斗
规则来源：器律条件增伤/目标优先是固定规则，不是事件监听
判什么：目标性别、护盾、血气比例、等级条件，以及目标优先排序。
不判什么：不判具体器律卡与事件窗口。
覆盖：game/core/combat/fixed_rules.py。
反例：条件增伤被写成监听事件。
"""
from types import SimpleNamespace

import pytest

from game.core.combat.fixed_rules import FixedDamageRule, TargetCondition, TargetPriority

COVERS = ("game/core/combat/fixed_rules.py",)
ALWAYS = False


def _fighter(**overrides):
    attrs = {"血气上限": 1000, "攻击": 100, "防御": 50}
    attrs.update(overrides.pop("attributes", {}))
    values = {
        "attributes": attrs,
        "health": 1000,
        "shield": 0.0,
        "gender": "男",
        "level": 10,
        "statuses": [],
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_gender_condition_multiplies_only_matching_target() -> None:
    rule = FixedDamageRule(TargetCondition(gender="男"), 1.15)
    assert rule.apply(_fighter(), _fighter(), 100) == pytest.approx(115)
    assert rule.apply(_fighter(), _fighter(gender="女"), 100) == 100


def test_shield_and_health_conditions() -> None:
    shielded = TargetCondition(has_shield=True)
    low = TargetCondition(health_ratio_at_most=0.3)
    assert shielded.matches(_fighter(), _fighter(shield=10))
    assert not shielded.matches(_fighter(), _fighter())
    assert low.matches(_fighter(), _fighter(health=200))
    assert not low.matches(_fighter(), _fighter(health=500))


def test_target_priority_prefers_lowest_health_ratio() -> None:
    priority = TargetPriority("血气比例")
    low = _fighter(health=100)
    high = _fighter(health=900)
    assert sorted((high, low), key=priority.key)[0] is low
