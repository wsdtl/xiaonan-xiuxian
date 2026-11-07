"""判据 战斗-134｜主动冷却

域：战斗
规则来源：主动技能施放后进入冷却，冷却行动内不得再次施放
判什么：单技能角色连续行动，技能按冷却间隔施放，不会每行动都触发。
不判什么：不判冷却缩减与多技能轮询。
覆盖：game/core/combat/engine.py、data/战斗/内容/功法/710002-方向/400201。
反例：冷却0化，技能每回合都施放。
"""
import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = ("game/core/combat/engine.py", "data/战斗/内容/功法/710002-方向/400201")
ALWAYS = False


def _actor() -> CombatantSpec:
    return CombatantSpec(
        id="cooldown-actor",
        name="冷却修士",
        attributes={
            "力量": 10,
            "血气上限": 100000,
            "气血上限": 100000,
            "神魂上限": 100000,
            "精神上限": 100000,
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
        health=100000,
        spirit=100000,
        soul=100000,
        build=(CombatBuildRef("功法", "400201", "0"),),
    )


def _target() -> CombatantSpec:
    return CombatantSpec(
        id="cooldown-target",
        name="木桩",
        attributes={
            "力量": 1,
            "血气上限": 1000000,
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


def test_active_skill_waits_for_cooldown(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((_actor(),), (_target(),), seed=3, action_limit=9)
        )
    )
    casts = [
        event
        for event in result.events
        if event.kind == "技能施放后"
        and event.values.get("技能") == "功法002-1"
    ]
    assert 1 <= len(casts) <= 3, len(casts)
