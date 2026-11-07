"""判据 战斗-141｜派生管线

域：战斗
规则来源：派生属性按优先级单向计算，无环、每条一次、源属性只消费一次
判什么：力量派生、防御消费、溢出上限、循环拒绝。
不判什么：不判具体器律数值与状态触发。
覆盖：game/core/combat/derivation.py。
反例：同一条防御派生被两条规则重复消费，或派生图成环。
"""
import pytest

from game.core.combat.derivation import (
    DerivationError,
    DerivationPipeline,
    DerivationRule,
)

COVERS = ("game/core/combat/derivation.py",)
ALWAYS = False


def test_strength_derives_attack_and_soul_once() -> None:
    pipeline = DerivationPipeline(
        (
            DerivationRule("力量→攻击", "力量", "攻击", 0.6, 10),
            DerivationRule("力量→神识", "力量", "神识", 0.6, 10),
        )
    )
    result = pipeline.apply({"力量": 10})
    assert result["攻击"] == 6
    assert result["神识"] == 6


def test_source_is_consumed_only_once() -> None:
    pipeline = DerivationPipeline(
        (
            DerivationRule("防御→攻击", "防御", "攻击", 0.1, 10, True),
            DerivationRule("防御→暴击", "防御", "暴击率", 0.1, 20, True),
        )
    )
    result = pipeline.apply({"防御": 100})
    assert result["攻击"] == 10
    assert "暴击率" not in result


def test_overflow_uses_only_excess() -> None:
    pipeline = DerivationPipeline(
        (
            DerivationRule(
                "暴击溢出→攻击",
                "暴击率",
                "攻击",
                1.0,
                10,
                True,
                source_cap=100,
            ),
        )
    )
    result = pipeline.apply({"暴击率": 150})
    assert result["攻击"] == 50


def test_cycle_is_rejected() -> None:
    with pytest.raises(DerivationError):
        DerivationPipeline(
            (
                DerivationRule("攻击→防御", "攻击", "防御", 0.1),
                DerivationRule("防御→攻击", "防御", "攻击", 0.1),
            )
        )

def test_priority_is_deterministic_and_target_can_replace() -> None:
    pipeline = DerivationPipeline(
        (
            DerivationRule("先加", "源", "目标", 1.0, 10),
            DerivationRule("覆盖", "源", "目标", 2.0, 20, replace_target=True),
        )
    )
    result = pipeline.apply({"源": 5})
    assert result["目标"] == 10
