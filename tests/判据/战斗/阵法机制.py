"""判据 战斗-152｜阵法机制

域：战斗 / 阵法
规则来源：阵法先冲敌方阵基，承载吸收后溢出；轮转层数放大冲击
判什么：阵基承载会下降/崩解；后续轮转冲击高于首轮
不判什么：不判具体平衡值
覆盖：game/core/combat/engine.py、data/物品/内容/阵法/
反例：承载不扣、崩解不触发、轮转成长无效
"""
import asyncio

from game.core.combat import CombatantSpec, CombatFormationSpec, CombatRequest

COVERS = ("game/core/combat/engine.py", "data/物品/内容/阵法/")
ALWAYS = False
ATTR = {
    "力量": 10,
    "气血上限": 100000,
    "血气上限": 100000,
    "神魂上限": 100000,
    "精神上限": 1000,
    "防御": 10,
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


def _actor(combatant_id: str) -> CombatantSpec:
    return CombatantSpec(
        id=combatant_id,
        name=combatant_id,
        attributes=ATTR,
        level=10,
        health=100000,
        spirit=1000,
        soul=100000,
    )


def test_formation_capacity_collapses(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (_actor("left-capacity"),),
                (_actor("right-capacity"),),
                seed=31,
                action_limit=45,
                left_formations=(CombatFormationSpec("530001", "黄品", position=0, target_policy="前排"),),
                right_formations=(CombatFormationSpec("530001", "黄品", position=0, target_policy="前排"),),
            )
        )
    )
    right = next(value for value in result.formations if value.side == 1)
    assert right.remaining_capacity < right.capacity or right.collapsed


def test_formation_rotation_growth_raises_impact(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (_actor("left-growth"),),
                (_actor("right-growth"),),
                seed=37,
                action_limit=45,
                left_formations=(CombatFormationSpec("530001", "黄品", position=0, target_policy="前排"),),
            )
        )
    )
    impacts = [
        float(event.values.get("冲击数值") or 0)
        for event in result.events
        if event.kind == "阵法冲击后"
    ]
    assert len(impacts) >= 2
    assert impacts[1] > impacts[0]
