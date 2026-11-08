"""判据 战斗-105｜种族武器适配

域：战斗
规则来源：种族只保留寿元系数与稀疏武器适配，适配作用于武器
判什么：御蛊族拿 710019 时适配 1.2，攻魂系数从 0.5 升到 0.6。
不判什么：不判寿元与其它种族。
覆盖：见 COVERS。
反例：种族适配没有进入战斗快照，所有种族拿同一把武器数值相同。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand

COVERS = ("game/core/character/", "data/角色/内容/种族/")
ALWAYS = False


def test_race_weapon_affinity(services, data_service) -> None:
    game_user_id = "race-affinity"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-race", "御蛊族甲", "男", (15, 17), "御蛊族"
            )
        )
    )
    uids, mutation, _ = asyncio.run(
        services.core.character.plan_weapon_batch(
            game_user_id, (("710019", "凡器", 1),)
        )
    )
    uid = uids[0]
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(game_user_id, "buy-race", "测试武器", (mutation,), {})
        )
    )
    equip = asyncio.run(
        services.core.character.plan_weapon_equip(game_user_id, weapon_uid=uid)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(game_user_id, "equip-race", "测试装备", (equip,), {})
        )
    )
    spec = asyncio.run(services.core.character.combatant(game_user_id))
    coefficients = data_service.entity("武器", "710019")["攻魂系数"]
    assert spec.attack_ratio == coefficients["攻击"] * 1.2
    assert spec.soul_ratio == coefficients["神识"] * 1.2
