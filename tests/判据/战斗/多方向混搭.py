"""判据 战斗-104｜多方向混搭

域：战斗
规则来源：玩家可自由混搭不同方向的功法/真意，不被职业或套装锁死
判什么：同时装 6 张不同方向功法 + 6 张不同方向真意，真实战斗仍能造成伤害。
不判什么：不判具体伤害、胜率与出手顺序。
覆盖：见 COVERS。
反例：装配只接受同一方向，或跨方向卡进战斗解析失败。
"""
import asyncio

from game.core.combat import CombatBuildRef, CombatRequest, CombatantSpec

COVERS = ("game/core/combat/", "game/core/character/")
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


def _first_six(data_service, category: str) -> tuple[str, ...]:
    seen = set()
    result = []
    for content_id, value in sorted(data_service.entities(category).items()):
        direction = str(value.get("方向") or "")
        if direction in seen:
            continue
        seen.add(direction)
        result.append(content_id)
        if len(result) == 6:
            break
    return tuple(result)


def test_mixed_directions_fight(services, data_service) -> None:
    build = []
    for index, content_id in enumerate(_first_six(data_service, "功法"), start=1):
        build.append(CombatBuildRef("功法", content_id, f"left:g{index}", index))
    for index, content_id in enumerate(_first_six(data_service, "真意"), start=1):
        build.append(CombatBuildRef("真意", content_id, f"left:y{index}", index))
    left = CombatantSpec(
        id="left",
        name="杂学",
        attributes=ATTRIBUTES,
        level=10,
        health=1000,
        spirit=1000,
        soul=1000,
        attack_ratio=1.0,
        soul_ratio=1.0,
        build=tuple(build),
    )
    right = CombatantSpec(
        id="right",
        name="靶",
        attributes={**ATTRIBUTES, "力量": 0, "攻击": 0, "神识": 0, "速度": 50},
        level=10,
        health=1000,
        spirit=1000,
        soul=1000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((left,), (right,), seed=11, action_limit=12)
        )
    )
    target = result.right_results[0]
    assert target.health < 1000 or target.soul < 1000
