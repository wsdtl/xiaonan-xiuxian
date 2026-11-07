"""判据 战斗-150｜阵法冲击

域：战斗 / 阵法
规则来源：阵法轮转链外触发；冲击同时扣气血与神魂；结果可观察。
判什么：一次真实阵法轮转后，目标气血和神魂扣除相同数值。
不判什么：不判阵基崩解与多阵法叠加。
覆盖：game/core/combat/engine.py、data/物品/内容/阵法/。
反例：阵法只扣气血不扣神魂。
"""
import asyncio

from game.core.combat import CombatantSpec, CombatFormationSpec, CombatRequest

COVERS = ("game/core/combat/", "data/物品/内容/阵法/")
ALWAYS = False
ATTRIBUTES = {
    "力量": 0,
    "气血上限": 100000,
    "血气上限": 100000,
    "神魂上限": 100000,
    "精神上限": 1000,
    "防御": 0,
    "速度": 10,
    "命中率": 100,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def test_formation_damages_health_and_soul_together(services) -> None:
    left = CombatantSpec(
        id="formation-left",
        name="布阵者",
        attributes=ATTRIBUTES,
        level=10,
        health=100000,
        spirit=1000,
        soul=100000,
    )
    right = CombatantSpec(
        id="formation-right",
        name="受阵者",
        attributes={**ATTRIBUTES, "速度": 1},
        level=10,
        health=100000,
        spirit=1000,
        soul=100000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (left,),
                (right,),
                seed=17,
                action_limit=20,
                left_formations=(
                    CombatFormationSpec("530001", "黄品", position=0),
                ),
            )
        )
    )
    assert result.formations
    assert result.formations[0].rotations >= 1

    target = result.right_results[0]
    assert target.health < 100000
    assert target.soul < 100000
    assert 100000 - target.health == 100000 - target.soul



def test_formation_overflow_spills_to_next_target(services) -> None:
    left = CombatantSpec(
        id="overflow-left",
        name="布阵者",
        attributes=ATTRIBUTES,
        level=10,
        health=100000,
        spirit=1000,
        soul=100000,
    )
    right = tuple(
        CombatantSpec(
            id=f"overflow-{index}",
            name=f"受阵者{index}",
            attributes={**ATTRIBUTES, "速度": 1},
            level=10,
            health=10 if index < 3 else 1000,
            spirit=1000,
            soul=10 if index < 3 else 1000,
        )
        for index in range(4)
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (left,),
                right,
                seed=23,
                action_limit=20,
                left_formations=(
                    CombatFormationSpec(
                        "530001",
                        "黄品",
                        position=0,
                        target_policy="前排",
                    ),
                ),
            )
        )
    )
    results = result.right_results
    assert all(value.health == 0 and value.soul == 0 for value in results[:3])
    assert results[3].health < 1000
    assert 1000 - results[3].health == 1000 - results[3].soul
