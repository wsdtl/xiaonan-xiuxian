"""判据 角色-110｜五十五构筑实战

域：角色
规则来源：55 套构筑都能从道藏整套装配并进入战斗快照
判什么：一次取得全部 330+330 张卡，然后逐套装配 55 次，每次都是 12 引用。
不判什么：不判每套强度与胜负。
覆盖：见 COVERS。
反例：只有第一套能装，后续构筑被旧所有权或槽位卡住。
"""

import asyncio

from game.core.asset import CultivationAcquisition
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand

COVERS = ("game/core/character/", "game/core/asset/", "data/战斗/内容/构筑/")
ALWAYS = False


def test_all_builds_assemble(services, data_service) -> None:
    game_user_id = "all-builds"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-builds", "全构筑甲", "男", (15, 17), ""
            )
        )
    )
    builds = data_service.entities("构筑")
    acquisitions = tuple(
        CultivationAcquisition(category, content_id, "01")
        for build in builds.values()
        for category in ("功法", "真意")
        for content_id in build[category]
    )
    plan = asyncio.run(
        services.core.asset.plan_cultivation_acquisitions(game_user_id, acquisitions)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id, "own-builds", "测试取得", plan.operations, {}
            )
        )
    )
    for build_id, build in builds.items():
        slots = {
            category: [
                {"编号": content_id, "品级": "01"} for content_id in build[category]
            ]
            for category in ("功法", "真意")
        }
        assembly = asyncio.run(
            services.core.character.plan_assembly(game_user_id, {**slots, "器律": []})
        )
        asyncio.run(
            services.core.database.commit(
                TransactionCommand(
                    game_user_id,
                    f"assemble-{build_id }",
                    "测试整套装配",
                    assembly.operations,
                    {},
                )
            )
        )
        profile = asyncio.run(services.core.character.profile(game_user_id))
        assert len(profile.equipped_content) == 12, build_id
        spec = asyncio.run(services.core.character.combatant(game_user_id))
        assert len(spec.build) == 12, build_id
