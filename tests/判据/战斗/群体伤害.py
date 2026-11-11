"""判据 战斗-166｜群体伤害

域：战斗 / 伤害
规则来源：群体伤害 = 选择目标 + 最多目标 + 群体衰减，不新增复合原子
判什么：目标截断、首个目标不衰减、后续按 falloff^(i-1) 选目标
不判什么：不判实际伤害数值、不判控制/治疗
覆盖：game/core/combat/mechanics.py、data/战斗/定义/原子能力.json
反例：所有目标都吃满伤害，或最多目标不生效
"""
import json
from pathlib import Path

from game.core.combat.mechanics import AbilityRuntime
from game.core.combat.models import Fighter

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


def test_group_damage_fields_are_declared_on_both_damage_atoms() -> None:
    schema = json.loads(
        Path("data/战斗/定义/原子能力.json").read_text(encoding="utf-8")
    )
    for ability in ("造成伤害", "双资源伤害"):
        fields = schema[ability]["字段"]
        assert "最多目标" in fields, ability
        assert "群体衰减" in fields, ability


def test_group_damage_defaults_to_full_damage() -> None:
    targets = [_fighter("甲"), _fighter("乙")]
    selected, falloff = AbilityRuntime._group_damage_targets({}, targets)
    assert len(selected) == 2
    assert falloff == 1.0
