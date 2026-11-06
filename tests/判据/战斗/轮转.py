"""判据 战斗-118｜阿咸轮转

域：战斗
规则来源：三轮询功法进游标，三应对功法只由敌方行动触发
判什么：主动行动始终只轮询直拳/二连/换气；应对不抢主动游标。
不判什么：不判应对触发频率、具体伤害与胜率。
覆盖：data/战斗/内容/构筑/600001、data/战斗/内容/功法/710001-方向。
反例：应对功法也进主动游标，六个技能排队。
"""

import asyncio

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = ("data/战斗/内容/构筑/600001", "data/战斗/内容/功法/710001-方向/")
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


def _target(target_id: str) -> CombatantSpec:
    return CombatantSpec(
        id=target_id,
        name="轮转木桩",
        attributes={
            "力量": 0,
            "血气上限": 1000000000,
            "气血上限": 1000000000,
            "神魂上限": 1000000000,
            "精神上限": 1000000000,
            "防御": 0,
            "速度": 0,
            "命中率": 0,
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


def test_axian_only_three_polling_skills(services, data_service) -> None:
    attacker = CombatantSpec(
        id="axian-rotation",
        name="阿咸轮转",
        attributes={
            "力量": 100,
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
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (attacker,),
                (_target("axian-target"),),
                seed=7,
                action_limit=18,
            )
        )
    )
    polling_names = {"咸鱼直拳", "拍浪二连", "收线换气"}
    skill_events = [
        event
        for event in result.events
        if event.kind == "技能施放后"
        and str(event.values.get("技能") or event.text) in polling_names
    ]
    names = [str(event.values.get("技能") or event.text) for event in skill_events]
    assert set(names) == {"咸鱼直拳", "拍浪二连", "收线换气"}, names
    assert names[:9] == [
        "咸鱼直拳",
        "拍浪二连",
        "收线换气",
        "咸鱼直拳",
        "拍浪二连",
        "收线换气",
        "咸鱼直拳",
        "拍浪二连",
        "收线换气",
    ], names
