"""判据 战斗-134｜主动冷却

域：战斗
规则来源：主动技能合法发动后进入冷却，同一行动内不会重复施放
判什么：冷却1的主动技能在每个行动施放一次，不会同一行动重复。
不判什么：不判冷却缩减与多技能轮询。
覆盖：game/core/combat/engine.py、data/战斗/内容/功法/600002-雨落惊弦/400201。
反例：冷却0化，技能每回合都施放。
"""
import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = ("game/core/combat/engine.py", "data/战斗/内容/功法/600002-雨落惊弦/400201")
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
        and event.values.get("技能") == "穿云箭"
    ]
    assert 4 <= len(casts) <= 5, len(casts)
