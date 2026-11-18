"""判据 战斗-197｜恢复丹双资源

域：战斗
规则来源：气血恢复丹同时恢复血气与神魂（使用效果「恢复血气神魂」）
判什么：带神魂比例的恢复丹在自动服丹时同时抬高血气与神魂；不带神魂比例的老丹只回血气。
不判什么：不判战外服丹与灵宝加成。
覆盖：game/core/combat/engine.py、game/core/combat/contracts.py。
反例：气血丹只回血气，神魂不动。
"""

import asyncio

from game.core.combat import CombatantSpec, CombatMedicineSpec, CombatRequest

COVERS = ("game/core/combat/engine.py", "game/core/combat/contracts.py")
ALWAYS = False


def _actor(*, soul=100):
    return CombatantSpec(
        id="dual-recovery-actor",
        name="服丹者",
        attributes={
            "力量": 10,
            "血气上限": 1000,
            "气血上限": 1000,
            "神魂上限": 1000,
            "精神上限": 1000,
            "防御": 0,
            "速度": 100,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=100,
        spirit=900,
        soul=soul,
        auto_medicine=True,
        medicine_threshold=0.5,
        inventory={"dual-heal": 1},
    )


def _target():
    return CombatantSpec(
        id="dual-recovery-target",
        name="木桩",
        attributes={
            "力量": 1,
            "气血上限": 1000000,
            "神魂上限": 1000000,
            "精神上限": 1000000,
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
    )


def _run(services, actor, spec):
    return asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (actor,),
                (_target(),),
                seed=11,
                action_limit=1,
                medicine_definitions=(spec,),
                medicine_selection_strategy="缺口优先",
            )
        )
    )


def test_blood_medicine_also_restores_soul(services) -> None:
    actor = _actor(soul=100)
    spec = CombatMedicineSpec("dual-heal", "100004", "黄品", "血气", 10, 1, 8.0)
    result = _run(services, actor, spec)
    assert result.left.health > 100
    assert result.left.soul > 100
    event = next(e for e in result.events if e.kind == "使用丹药后")
    assert "神魂" in event.tags
    assert event.values.get("神魂实际数值", 0) > 0


def test_blood_medicine_without_soul_ratio_keeps_soul(services) -> None:
    actor = _actor(soul=100)
    spec = CombatMedicineSpec("dual-heal", "100004", "黄品", "血气", 10, 1)
    result = _run(services, actor, spec)
    assert result.left.health > 100
    assert result.left.soul == 100
