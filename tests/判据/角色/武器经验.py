"""判据 角色-103｜武器经验

域：角色
规则来源：只有当前装备的武器吃经验，未装备实例保持独立等级
判什么：人物有两把武器时，给一次武器经验，只有当前装备那把成长。
不判什么：不判经验曲线具体数值。
覆盖：见 COVERS。
反例：一次经验把武器库里所有武器一起升级。
"""

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand

COVERS = ("game/core/character/",)
ALWAYS = False


def test_only_equipped_weapon_gains(services) -> None:
    game_user_id = "weapon-exp"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-exp", "武器经验甲", "男", (15, 17), ""
            )
        )
    )
    uids, mutation, _ = asyncio.run(
        services.core.character.plan_weapon_batch(
            game_user_id, (("710002", "凡器", 1),)
        )
    )
    uid = uids[0]
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(game_user_id, "buy-exp", "测试武器", (mutation,), {})
        )
    )
    profile = asyncio.run(services.core.character.profile(game_user_id))
    equipped = profile.weapon.uid
    assert equipped != uid
    growth = asyncio.run(
        services.core.character.plan_growth(game_user_id, weapon_experience=100000)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id, "grow-exp", "测试经验", growth.operations, {}
            )
        )
    )
    after = asyncio.run(services.core.character.profile(game_user_id))
    by_uid = {value.uid: value for value in after.weapons}
    assert by_uid[equipped].level > 1
    assert by_uid[uid].level == 1
    assert by_uid[uid].experience == 0
