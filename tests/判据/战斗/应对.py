"""判据 战斗-121｜应对功法

域：战斗
规则来源：应对功法不进主动游标，只由敌方行动触发，触发时正常付精神/落冷却
判什么：敌方放技能、结束行动、造成伤害时，400104/400105/400106 以触发技能施放。
不判什么：不判触发概率、伤害与胜率。
覆盖：data/战斗/内容/构筑/600001、data/战斗/内容/功法/710001-方向。
反例：应对功法也出现在主动游标里，或触发时无视精神/冷却。
"""

import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = ("data/战斗/内容/构筑/600001", "data/战斗/内容/功法/710001-方向/")
ALWAYS = False


def _build(data_service):
    build = data_service.entity("构筑", "600001")
    return tuple(
        CombatBuildRef("功法", str(content_id), str(index))
        for index, content_id in enumerate(build["功法"])
    ) + tuple(
        CombatBuildRef("真意", str(content_id), str(index))
        for index, content_id in enumerate(build["真意"])
    )


def _combatant(
    combat_id: str, name: str, build, *, health: float, speed: float, strength: float
) -> CombatantSpec:
    return CombatantSpec(
        id=combat_id,
        name=name,
        attributes={
            "力量": strength,
            "血气上限": max(health, 1),
            "气血上限": max(health, 1),
            "神魂上限": 1000000,
            "精神上限": 1000000,
            "防御": 0,
            "速度": speed,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=health,
        soul=1000000,
        spirit=1000000,
        build=build,
    )


def test_axian_reactive_skills_trigger(services, data_service) -> None:
    attacker = _combatant(
        "axian-reactive",
        "应对阿咸",
        _build(data_service),
        health=100000,
        speed=100,
        strength=100,
    )
    target = _combatant(
        "axian-reactive-target",
        "出招木桩",
        (CombatBuildRef("功法", "400101", "0"),),
        health=1000000000,
        speed=100,
        strength=10,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((attacker,), (target,), seed=17, action_limit=12)
        )
    )
    polling_names = {"咸鱼直拳", "拍浪二连", "收线换气"}
    triggered_names = {"翻浪勾拳", "甩竿扫腿", "咸鱼翻身"}
    triggered = [
        str(event.values.get("技能"))
        for event in result.events
        if event.kind == "技能施放后"
        and str(event.values.get("技能")) in triggered_names
    ]
    polling = [
        str(event.values.get("技能"))
        for event in result.events
        if event.kind == "技能施放后" and str(event.values.get("技能")) in polling_names
    ]
    assert {"翻浪勾拳", "甩竿扫腿", "咸鱼翻身"} <= set(triggered), triggered
    assert set(polling) == {"咸鱼直拳", "拍浪二连", "收线换气"}, polling
    assert result.left.spirit < 1000000, result.left.spirit
    assert result.left.cooldowns, result.left.cooldowns
    assert any(event.kind == "应对发动后" for event in result.events)
    assert any(
        event.kind == "技能施放后"
        and str(event.values.get("技能")) == "翻浪勾拳"
        and str(event.values.get("链窗口")) == "应对"
        for event in result.events
    )
