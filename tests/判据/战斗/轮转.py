"""判据 战斗-118｜阿咸轮转

域：战斗
规则来源：三核心短冷却 + 三终结长冷却，六功法不固定六拍轮播
判什么：前六次行动按核心→终结；之后核心继续转，终结按冷却插入。
不判什么：不判具体伤害与胜率。
覆盖：data/战斗/内容/构筑/600001、data/战斗/内容/功法/710001-方向。
反例：六个功法全部 0 冷却，回到固定六拍。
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
        health=1000000000,
        soul=1000000000,
    )


def test_axian_rotation_inserts_finishers(services, data_service) -> None:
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
    skill_events = [event for event in result.events if event.kind == "技能施放后"]
    names = [str(event.values.get("技能") or event.text) for event in skill_events]
    assert names[:6] == [
        "咸鱼直拳",
        "拍浪二连",
        "收线换气",
        "翻浪勾拳",
        "甩竿扫腿",
        "咸鱼翻身",
    ], names
    assert names[6:9] == ["咸鱼直拳", "拍浪二连", "收线换气"], names
    assert "翻浪勾拳" not in names[6:9], names
