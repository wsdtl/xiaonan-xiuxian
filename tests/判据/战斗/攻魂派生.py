"""判据 战斗-101｜攻魂派生

域：战斗
规则来源：力量 × 攻魂系数 × 种族适配
判什么：初始人族赤手空拳的快照里力量为 5，攻魂系数为 0.6/0.6。
不判什么：不判实际伤害。
覆盖：见 COVERS。
反例：攻击仍直接由武器攻击加成。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand

COVERS = ("game/core/character/", "game/core/combat/")
ALWAYS = False


def test_attack_and_soul_ratio(services, data_service) -> None:
    game_user_id = "ratio-a"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-ratio", "比值甲", "男", (15, 17), ""
            )
        )
    )
    spec = asyncio.run(services.core.character.combatant(game_user_id))
    bloodline_fixed = services.core.bloodline.bloodline_fixed(spec.dna)
    assert spec.attributes["力量"] == 5 + float(bloodline_fixed.get("力量", 0.0))
    assert spec.attack_ratio == 0.6
    assert spec.soul_ratio == 0.6
    weapon = data_service.entity("武器", "710001")
    nonbase = weapon["六项非基础"]
    for name, value in nonbase.items():
        assert spec.attributes[name] >= value * 1.2, name
