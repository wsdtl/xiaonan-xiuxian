"""判据 战斗-166｜群体伤害

域：战斗 / 伤害
规则来源：群体伤害 = 选择目标 + 最多目标 + 群体衰减，不新增复合原子
判什么：目标截断、首个目标不衰减、后续按 falloff^(i-1)，双资源伤害同样承接一次溢出
不判什么：不判实际伤害数值、不判控制/治疗
覆盖：game/core/combat/mechanics.py、data/战斗/定义/原子能力.json
反例：所有目标都吃满伤害，或最多目标不生效
"""
import json
import random
from pathlib import Path
from types import SimpleNamespace

from game.core.combat.card_text import CardText
from game.core.combat.mechanics import AbilityRuntime
from game.core.combat.models import BattleContext, Fighter

COVERS = ("game/core/combat/mechanics.py", "data/战斗/定义/原子能力.json")
ALWAYS = False


def _fighter(name: str) -> Fighter:
    return Fighter(
        id=name,
        name=name,
        attributes={"血气上限": 100.0},
        health=100.0,
        spirit=100.0,
    )


def test_group_damage_caps_targets_and_falls_off() -> None:
    targets = [_fighter("甲"), _fighter("乙"), _fighter("丙")]
    selected, falloff = AbilityRuntime._group_damage_targets(
        {"最多目标": 2, "群体衰减": 0.5}, targets
    )
    assert [target.id for target in selected] == ["甲", "乙"]
    assert falloff == 0.5
    assert 1.0 == falloff**0
    assert 0.5 == falloff**1


def test_group_recovery_has_total_cap(services) -> None:
    engine = services.core.combat._require_engine()
    attributes = {
        "气血上限": 1000,
        "血气上限": 1000,
        "神魂上限": 1000,
        "精神上限": 1000,
        "护盾上限": 1000,
        "伤害加成": 100,
        "伤害减免": 0,
    }
    attacker = Fighter(
        id="healer", name="群疗", side=0, attributes=dict(attributes),
        health=1000, spirit=1000, soul=1000,
    )
    targets = [
        Fighter(
            id=f"heal-{index}", name=f"友{index}", side=0,
            attributes=dict(attributes), health=1000, spirit=1000, soul=1000,
        )
        for index in range(3)
    ]
    context = BattleContext(random.Random(1), attacker, targets[0], {}, engine=engine)
    context.left_team = [attacker, *targets]
    effect = {
        "能力": "恢复资源",
        "资源": "护盾",
        "数值": 100,
        "目标": {"能力": "选择目标", "范围": "己方", "选择全部": True},
        "总量上限": 150,
        "群体衰减": 1.0,
    }
    assert engine._ability_recover_resource(context, attacker, attacker, effect, 1.0)
    assert attacker.shield + sum(target.shield for target in targets) == 150.0


def test_chain_range_and_overflow_fields_are_declared() -> None:
    schema = json.loads(
        Path("data/战斗/定义/原子能力.json").read_text(encoding="utf-8")
    )
    assert "链式" in schema["选择目标"]["字段"]["范围"]["选项"]
    assert "溢出比例" in schema["造成伤害"]["字段"]
    assert "溢出比例" in schema["双资源伤害"]["字段"]
    assert schema["造成伤害"]["字段"]["溢出比例"]["最大"] == 50
    assert schema["双资源伤害"]["字段"]["溢出比例"]["最大"] == 50


def test_group_damage_overflow_carries_once(services) -> None:
    engine = services.core.combat._require_engine()
    attributes = {
        "力量": 100, "攻击": 100, "防御": 0, "气血上限": 1000,
        "神魂上限": 1000, "精神上限": 1000, "伤害加成": 100,
        "伤害减免": 0, "暴击率": 0, "抗暴率": 0, "命中率": 100,
        "闪避率": 0, "格挡率": 0,
    }
    attacker = Fighter(id="overflow-a", name="溢出", side=0, attributes=dict(attributes), health=1000, spirit=1000, soul=1000)
    targets = [
        Fighter(id=f"overflow-{index}", name=f"靶{index}", side=1, attributes=dict(attributes), health=50 if index == 0 else 1000, spirit=1000, soul=1000)
        for index in range(2)
    ]
    context = BattleContext(random.Random(1), attacker, targets[0], {}, engine=engine)
    context.left_team = [attacker]
    context.right_team = targets
    context.fighter_order = {fighter.id: index for index, fighter in enumerate([attacker, *targets])}
    effect = {
        "能力": "造成伤害", "数值": 100, "目标": {"能力": "选择目标", "范围": "敌方", "选择全部": True},
        "群体衰减": 0.0, "溢出比例": 50, "能否暴击": False, "能否闪避": False, "能否格挡": False,
    }
    assert engine._ability_damage(context, attacker, targets[0], effect, 1.0)
    assert targets[0].health == 0.0
    assert targets[1].health == 975.0


def test_double_damage_overflow_carries_once(services) -> None:
    engine = services.core.combat._require_engine()
    attributes = {
        "力量": 100, "攻击": 100, "防御": 0, "气血上限": 1000,
        "神魂上限": 1000, "精神上限": 1000, "伤害加成": 100,
        "伤害减免": 0, "暴击率": 0, "抗暴率": 0, "命中率": 100,
        "闪避率": 0, "格挡率": 0,
    }
    attacker = Fighter(
        id="dual-a", name="双资源", side=0,
        attributes=dict(attributes), health=1000, spirit=1000, soul=1000,
    )
    targets = [
        Fighter(
            id=f"dual-{index}", name=f"靶{index}", side=1,
            attributes=dict(attributes),
            health=50 if index == 0 else 1000,
            spirit=1000,
            soul=50 if index == 0 else 1000,
        )
        for index in range(2)
    ]
    context = BattleContext(random.Random(1), attacker, targets[0], {}, engine=engine)
    context.left_team = [attacker]
    context.right_team = targets
    context.fighter_order = {
        fighter.id: index for index, fighter in enumerate([attacker, *targets])
    }
    effect = {
        "能力": "双资源伤害",
        "数值": 100,
        "目标": {"能力": "选择目标", "范围": "敌方", "选择全部": True},
        "群体衰减": 0.0,
        "溢出比例": 50,
    }
    assert engine._ability_double_damage(context, attacker, targets[0], effect, 1.0)
    assert (targets[0].health, targets[0].soul) == (0.0, 0.0)
    assert (targets[1].health, targets[1].soul) == (975.0, 975.0)


def test_group_target_cost_uses_declared_target_count(services) -> None:
    engine = services.core.combat._require_engine()
    actor = _fighter("计费")
    skill = SimpleNamespace(
        spirit_cost=10.0,
        per_target_spirit_cost=5.0,
        group_target_count=4,
    )
    assert engine._skill_spirit_cost(actor, skill) == 30.0


def test_double_damage_has_card_text_and_group_tail() -> None:
    text = CardText({})._effect(
        {
            "能力": "双资源伤害",
            "数值": 100,
            "目标": {"能力": "选择目标", "范围": "敌方", "选择全部": True},
            "最多目标": 2,
            "群体衰减": 0.5,
            "溢出比例": 50,
        }
    )
    assert "双资源伤害" in text
    assert "最多2个目标" in text
    assert "第2个起每目标×0.5" in text
    assert "溢出50%给下一个目标" in text


def test_group_damage_fields_are_declared_on_both_damage_atoms() -> None:
    schema = json.loads(
        Path("data/战斗/定义/原子能力.json").read_text(encoding="utf-8")
    )
    for ability in ("造成伤害", "双资源伤害", "添加状态", "恢复资源"):
        fields = schema[ability]["字段"]
        assert "最多目标" in fields, ability
        assert "群体衰减" in fields, ability


def test_group_damage_defaults_to_full_damage() -> None:
    targets = [_fighter("甲"), _fighter("乙")]
    selected, falloff = AbilityRuntime._group_damage_targets({}, targets)
    assert len(selected) == 2
    assert falloff == 1.0


def test_group_damage_really_hits_multiple_targets(services) -> None:
    engine = services.core.combat._require_engine()
    attributes = {
        "力量": 100,
        "攻击": 100,
        "防御": 0,
        "气血上限": 1000,
        "神魂上限": 1000,
        "精神上限": 1000,
        "伤害加成": 100,
        "伤害减免": 0,
        "暴击率": 0,
        "抗暴率": 0,
        "命中率": 100,
        "闪避率": 0,
        "格挡率": 0,
    }
    attacker = Fighter(
        id="attacker", name="群攻", side=0, attributes=dict(attributes),
        health=1000, spirit=1000, soul=1000,
    )
    targets = [
        Fighter(
            id=f"target-{index}", name=f"靶{index}", side=1,
            attributes=dict(attributes), health=1000, spirit=1000, soul=1000,
        )
        for index in range(3)
    ]
    context = BattleContext(random.Random(1), attacker, targets[0], {}, engine=engine)
    context.left_team = [attacker]
    context.right_team = targets
    context.fighter_order = {
        fighter.id: index for index, fighter in enumerate([attacker, *targets])
    }
    effect = {
        "能力": "造成伤害",
        "名称": "群体测试",
        "数值": 100,
        "目标": {
            "能力": "选择目标",
            "范围": "敌方",
            "选择全部": True,
        },
        "最多目标": 2,
        "群体衰减": 0.5,
        "能否暴击": False,
        "能否闪避": False,
        "能否格挡": False,
    }
    assert engine._ability_damage(context, attacker, targets[0], effect, 1.0)
    assert [target.health for target in targets] == [900.0, 950.0, 1000.0]
