"""判据 战斗-177｜撤销行动

域：战斗
规则来源：春秋蝉在首次致命伤害时撤销触发行动，行动序继续且不重放
判什么：致命一击后行动被作废，古月方回到行动前气血；每场只撤销一次，不重放同一行动。
不判什么：不判蛊虫层数收益、回血与战斗外代价。
覆盖：game/core/combat/engine.py、game/core/combat/mechanics.py、data/战斗/内容/真意/600004-万蛊春秋/410401。
反例：撤销后重放同一行动，或第二次致命伤仍能撤销。
"""
import asyncio

from game.core.combat import (
    CombatBuildRef,
    CombatantSpec,
    CombatRequest,
    CombatStatusSpec,
)

COVERS = (
    "game/core/combat/engine.py",
    "game/core/combat/mechanics.py",
    "data/战斗/内容/真意/600004-万蛊春秋/410401-春秋蝉.json",
)
ALWAYS = False


def _gu(stacks: int = 6) -> CombatantSpec:
    return CombatantSpec(
        id="cancel-gu",
        name="古月方",
        attributes={
            "力量": 1,
            "气血上限": 100,
            "血气上限": 100,
            "神魂上限": 100,
            "精神上限": 100,
            "防御": 0,
            "速度": 1,
            "命中率": 0,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=5,
        soul=5,
        build=(CombatBuildRef("真意", "410401", "0"),),
        prepared_statuses=(
            CombatStatusSpec(
                name="蛊虫",
                category="正面",
                remaining_actions=999,
                duration_unit="整场战斗",
                stacks=stacks,
                maximum_stacks=6,
            ),
        ),
    )


def _killer() -> CombatantSpec:
    return CombatantSpec(
        id="cancel-killer",
        name="杀手",
        attributes={
            "力量": 100000,
            "攻击": 100000,
            "普通攻击威力": 1000,
            "气血上限": 100000,
            "神魂上限": 100000,
            "精神上限": 1000,
            "防御": 0,
            "速度": 1000,
            "命中率": 10000,
            "闪避率": 0,
            "暴击率": 100,
            "抗暴率": 0,
            "伤害加成": 100,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=100000,
        soul=100000,
        attack_ratio=1.0,
    )


def test_cancel_action_restores_and_does_not_replay(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((_gu(),), (_killer(),), seed=7, action_limit=1)
        )
    )
    assert result.actions == 1
    assert result.left.health == 5
    assert result.left.alive is True
    assert [event.kind for event in result.events].count("行动撤销") == 1


def test_cancel_requires_full_stacks(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((_gu(5),), (_killer(),), seed=7, action_limit=1)
        )
    )
    assert [event.kind for event in result.events].count("行动撤销") == 0
    assert result.left.alive is False


def test_cancel_action_only_once_per_battle(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((_gu(),), (_killer(),), seed=7, action_limit=2)
        )
    )
    assert [event.kind for event in result.events].count("行动撤销") == 1
    assert result.left.alive is False
