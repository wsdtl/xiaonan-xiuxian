"""判据 迁移-005｜整队入园

域：玩法/宗门
规则来源：当前代码行为与该领域测试
判什么：队伍整队进入宗门空间，外宗成员落到开辟坐标。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：整队入园规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand


def _create(services, uid: str, name: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(uid, f"创建:{uid}", name, "男", (21, 22), "")
        )
    )


def test_team_enter_kicks_non_sect_member_to_anchor(services) -> None:
    leader, member, outsider = "P:队伍甲", "P:队伍乙", "P:队伍丙"
    for uid, name in ((leader, "队甲"), (member, "队乙"), (outsider, "队丙")):
        _create(services, uid, name)
    sect = asyncio.run(
        services.core.sect.create(leader, "建队宗", "队宗", (21, 22))
    )
    asyncio.run(services.core.sect.invite(leader, member, "宗邀请"))
    asyncio.run(services.core.sect.accept(member, "宗接受"))
    asyncio.run(services.core.team.invite(leader, member, "队邀请甲"))
    asyncio.run(services.core.team.accept(member, "队接受甲"))
    asyncio.run(services.core.team.invite(leader, outsider, "队邀请乙"))
    asyncio.run(services.core.team.accept(outsider, "队接受乙"))

    asyncio.run(services.features.jiezhi.enter(leader, "进队空间"))

    leader_location = asyncio.run(services.core.location.current(leader))
    member_location = asyncio.run(services.core.location.current(member))
    outsider_location = asyncio.run(services.core.location.current(outsider))
    assert leader_location.space_type == "芥子空间"
    assert member_location.space_type == "芥子空间"
    assert outsider_location.space_type == "地表"
    assert outsider_location.xy == sect.anchor_xy
    assert asyncio.run(services.core.team.membership(outsider)) is None

COVERS = (
    "game/core/character/",
)
ALWAYS = False
