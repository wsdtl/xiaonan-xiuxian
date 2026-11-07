"""判据 战斗-131｜回合主动行为次数

域：战斗
规则来源：按构筑主动功法数生成每回合主动行为次数
判什么：CombatantSpec.actions_per_turn=2 时，同一行动者在一个回合连续执行两次主动行为。
不判什么：不判具体构筑卡牌数量与速度排序。
覆盖：game/core/combat/engine.py、game/core/combat/contracts.py。
反例：actions_per_turn 被忽略，仍然每回合只动一次。
"""

import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = ("game/core/combat/engine.py", "game/core/combat/contracts.py")
ALWAYS = False


def test_actions_per_turn_executes_multiple_behaviors(services) -> None:
    attacker = CombatantSpec(
        id="actions-actor",
        name="双动者",
        attributes={
            "力量": 100,
            "气血上限": 10000,
            "神魂上限": 10000,
            "精神上限": 1000,
            "防御": 0,
            "速度": 200,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=10000,
        soul=10000,
        build=(CombatBuildRef("功法", "400101", "0"),),
        actions_per_turn=2,
    )
    target = CombatantSpec(
        id="actions-target",
        name="慢靶",
        attributes={
            "力量": 0,
            "气血上限": 1000000,
            "神魂上限": 1000000,
            "精神上限": 1000,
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
        health=1000000,
        soul=1000000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((attacker,), (target,), seed=3, action_limit=2)
        )
    )
    casts = [
        event
        for event in result.events
        if event.kind == "技能施放后" and event.values.get("技能") == "咸鱼直拳"
    ]
    assert len(casts) == 2
