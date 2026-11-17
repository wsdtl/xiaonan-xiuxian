"""判据 战斗-120｜李洛克真意

域：战斗
规则来源：李洛克六条真意是条件/状态/反击法则，不是六张同模板伤害
判什么：真实战斗里能触发先手、眼准、顺、正面迎击。
不判什么：不判具体数值与触发概率。
覆盖：data/战斗/内容/构筑/600001、data/战斗/内容/真意/600001-体术之道。
反例：六张真意都只在行动开始打一次神识伤害。
"""

import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = ("data/战斗/内容/构筑/600001", "data/战斗/内容/真意/600001-体术之道/")
ALWAYS = False


def _techniques(data_service):
    build = data_service.entity("构筑", "600001")
    return tuple(
        CombatBuildRef("功法", str(content_id), str(index))
        for index, content_id in enumerate(build["功法"])
    ) + tuple(
        CombatBuildRef("真意", str(content_id), str(index))
        for index, content_id in enumerate(build["真意"])
    )


def test_axian_intents_trigger(services, data_service) -> None:
    attacker = CombatantSpec(
        id="axian-intents",
        name="李洛克真意",
        attributes={
            "力量": 100,
            "血气上限": 10000,
            "气血上限": 10000,
            "神魂上限": 10000,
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
        health=10000,
        soul=10000,
        build=_techniques(data_service),
    )
    target = CombatantSpec(
        id="axian-intents-target",
        name="真意木桩",
        attributes={
            "力量": 10,
            "血气上限": 1000000000,
            "气血上限": 1000000000,
            "神魂上限": 1000000000,
            "精神上限": 1000000000,
            "防御": 0,
            "速度": 80,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=1000000000,
        soul=1000000000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((attacker,), (target,), seed=11, action_limit=20)
        )
    )
    added = {
        str(event.values.get("状态"))
        for event in result.events
        if event.kind == "添加状态后"
    }
    assert {"先手", "眼准", "顺流"} <= added, added
    assert any(event.kind == "追加攻击后" for event in result.events)
    assert any(event.kind == "行动条变化后" for event in result.events)


def test_axian_survives_first_fatal_damage(services, data_service) -> None:
    attacker = CombatantSpec(
        id="axian-fatal",
        name="李洛克保命",
        attributes={
            "力量": 100,
            "血气上限": 10000,
            "气血上限": 10000,
            "神魂上限": 10000,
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
        health=1,
        soul=10000,
        build=_techniques(data_service),
    )
    target = CombatantSpec(
        id="axian-fatal-target",
        name="致命木桩",
        attributes={
            "力量": 1000,
            "血气上限": 1000000000,
            "气血上限": 1000000000,
            "神魂上限": 1000000000,
            "精神上限": 1000000000,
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
        health=1000000000,
        soul=1000000000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((attacker,), (target,), seed=13, action_limit=1)
        )
    )
    assert result.left.health > 0, result.left.health
