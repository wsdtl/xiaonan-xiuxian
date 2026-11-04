"""判据 迁移-004｜空间附近

域：玩法/宗门
规则来源：当前代码行为与该领域测试
判什么：同空间不同入园点按空间判定附近，忽略地表坐标。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：空间附近规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand


def test_space_nearby_ignores_surface_xy(services) -> None:
    leader, member = "P:邻甲", "P:邻乙"
    for uid, name, xy in ((leader, "邻甲", (21, 22)), (member, "邻乙", (80, 80))):
        asyncio.run(
            services.core.character.create(
                CharacterCreateCommand(uid, f"创建:{uid}", name, "男", xy, "")
            )
        )
    asyncio.run(services.core.sect.create(leader, "建邻宗", "邻宗", (21, 22)))
    asyncio.run(services.core.sect.invite(leader, member, "邻邀请"))
    asyncio.run(services.core.sect.accept(member, "邻接受"))
    asyncio.run(services.features.jiezhi.enter(leader, "邻进甲"))
    asyncio.run(services.features.jiezhi.enter(member, "邻进乙"))
    nearby = asyncio.run(services.core.location.nearby_players(leader))
    assert [value.user_id for value in nearby.values] == [member]
    assert nearby.values[0].distance_squared_meters == 0

COVERS = (
    "game/core/character/",
)
ALWAYS = False
