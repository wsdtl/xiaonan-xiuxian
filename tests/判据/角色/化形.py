"""判据 角色-109｜化形

域：角色
规则来源：太素坊化形可从种族登记表切换 10 个已设计种族，消耗万化易形丹
判什么：人族人物在太素坊吃丹化为精灵族，种族真实改变，武器适配跟着换。
不判什么：不判丹药价格与动画。
覆盖：见 COVERS。
反例：种族只能初始选择，化形只能看不能改。
"""

import asyncio

from game.core.asset import InventoryAdjustment
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand

COVERS = (
    "game/features/fanben/",
    "data/世界/内容/地点/特殊地点/太素坊/",
    "data/角色/内容/种族/",
)
ALWAYS = False


def test_fanben_changes_race(services, data_service) -> None:
    assert len(services.features.fanben._candidates) == 10
    game_user_id = "fanben-race"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-fanben", "化形甲", "男", (60, 52), ""
            )
        )
    )
    uids, weapon_mutation, _ = asyncio.run(
        services.core.character.plan_weapon_batch(
            game_user_id, (("710002", "凡器", 1),)
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id, "grant-weapon", "测试武器", (weapon_mutation,), {}
            )
        )
    )
    equip = asyncio.run(
        services.core.character.plan_weapon_equip(game_user_id, weapon_uid=uids[0])
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(game_user_id, "equip-weapon", "测试装备", (equip,), {})
        )
    )
    coefficients = data_service.entity("武器", "710002")["攻魂系数"]
    before = asyncio.run(services.core.character.combatant(game_user_id))
    assert before.attack_ratio == coefficients["攻击"]
    grant = asyncio.run(
        services.core.asset.plan_inventory_changes(
            game_user_id, (InventoryAdjustment("160005", "01", 1),)
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id, "grant-fanben", "测试赠丹", grant.operations, {}
            )
        )
    )
    result = asyncio.run(
        services.features.fanben.change(game_user_id, "change-fanben", "精灵族")
    )
    assert result.race_after == "精灵族"
    profile = asyncio.run(services.core.character.profile(game_user_id))
    assert profile.race == "精灵族"
    after = asyncio.run(services.core.character.combatant(game_user_id))
    assert after.attack_ratio == coefficients["攻击"] * 1.2
