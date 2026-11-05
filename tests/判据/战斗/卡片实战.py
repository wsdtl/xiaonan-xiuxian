"""判据 战斗-103｜卡片实战

域：战斗
规则来源：功法主动技能与真意被动监听必须能在真实战斗里造成伤害
判什么：把 400101 功法与 410101 真意装进战斗快照，真实执行后靶子掉血或掉神魂。
不判什么：不判胜负、具体伤害与行动数。
覆盖：见 COVERS。
反例：卡片数据里有造成伤害节点，但战斗核心不执行。
"""
import asyncio

from game.core.combat import CombatBuildRef, CombatRequest, CombatantSpec

COVERS = ("game/core/combat/", "data/战斗/内容/功法/", "data/战斗/内容/真意/")
ALWAYS = False

ATTRIBUTES = {
    "力量": 100,
    "气血上限": 1000,
    "神魂上限": 1000,
    "精神上限": 1000,
    "防御": 0,
    "速度": 100,
    "命中率": 100,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def test_cards_damage_in_battle(services) -> None:
    left = CombatantSpec(
        id="left",
        name="左",
        attributes=ATTRIBUTES,
        level=10,
        health=1000,
        spirit=1000,
        soul=1000,
        attack_ratio=1.0,
        soul_ratio=1.0,
        build=(
            CombatBuildRef("功法", "400101", "left:1", 1),
            CombatBuildRef("真意", "410101", "left:2", 1),
        ),
    )
    right = CombatantSpec(
        id="right",
        name="右",
        attributes={**ATTRIBUTES, "力量": 0, "攻击": 0, "神识": 0, "速度": 50},
        level=10,
        health=1000,
        spirit=1000,
        soul=1000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((left,), (right,), seed=7, action_limit=12)
        )
    )
    target = result.right_results[0]
    assert target.health < 1000 or target.soul < 1000
