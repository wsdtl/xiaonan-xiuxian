"""判据 角色-102｜武器实例

域：角色
规则来源：武器普通实例、唯一 uid、可切换、可转移
判什么：创建人物后有武器实例；购买生成新实例；切换与转移都保留 uid。
不判什么：不判武器数值。
覆盖：见 COVERS。
反例：武器仍是单件字段，或转移后 uid/等级丢失。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateAddress, TransactionCommand

COVERS = (
    "game/core/character/",
    "game/core/trade/",
    "game/core/forging/",
    "game/core/asset/",
    "game/core/sect_assets/",
    "game/cmd/",
    "game/features/",
)
ALWAYS = False


def _create(services, game_user_id: str, name: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, f"create-{game_user_id }", name, "男", (15, 17), ""
            )
        )
    )


def test_weapon_instances(services) -> None:
    _create(services, "weapon-a", "武器甲")
    _create(services, "weapon-b", "武器乙")
    snapshot = asyncio.run(
        services.core.database.get(StateAddress("weapon-a", "weapon", "main"))
    )
    state = snapshot.value
    uid = state["装备"]
    assert uid in state["实例"]
    assert state["实例"][uid]["编号"] == "710001"
    profile = asyncio.run(services.core.character.profile("weapon-a"))
    assert profile.weapon.uid == uid
    assert len(profile.weapons) == 1

    new_uid, mutation, count = asyncio.run(
        services.core.character.plan_weapon_purchase("weapon-a", content_id="710002")
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("weapon-a", "buy-w", "买武器", (mutation,), {})
        )
    )
    equip = asyncio.run(
        services.core.character.plan_weapon_equip("weapon-a", weapon_uid=new_uid)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("weapon-a", "equip-w", "换武器", (equip,), {})
        )
    )
    left, right = asyncio.run(
        services.core.character.plan_weapon_transfer(
            "weapon-a", "weapon-b", weapon_uid=new_uid
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("weapon-a", "trade-w", "转武器", (left, right), {})
        )
    )
    target = asyncio.run(
        services.core.database.get(StateAddress("weapon-b", "weapon", "main"))
    ).value
    assert new_uid in target["实例"]
    assert target["实例"][new_uid]["等级"] == 1
    assembly = asyncio.run(
        services.core.character.plan_assembly(
            "weapon-a",
            {"功法": [None] * 6, "真意": [None] * 6, "器律": []},
        )
    )
    assert assembly.operations
    growth = asyncio.run(
        services.core.character.plan_growth("weapon-a", weapon_experience=100000)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                "weapon-a", "grow-w", "测试武器成长", growth.operations, {}
            )
        )
    )
    grown = asyncio.run(services.core.character.profile("weapon-a"))
    assert grown.weapon.level > 1
    assert grown.weapon.stage == "凡器"
