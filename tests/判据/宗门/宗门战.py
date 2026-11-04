"""判据 宗门-002｜宗门战

域：宗门
规则来源：game/core/sect_war 与 game/features/zongmen_zhan 的当前代码
判什么：两个已建宗、已同行的角色可发起约战；约战返回待应战视图，当前战可读回同一 war_id。
不判什么：不判旧押注、旧阵法端到端或历史战报；这些旧链路已不按当前代码保留。
覆盖：见 COVERS。
反例：约战落不到待应战，或 current 读不回同一场。
"""
from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand

COVERS = (
    "game/core/character/",
    "game/core/sect/",
    "game/core/sect_war/",
    "game/features/zongmen_zhan/",
)
ALWAYS = False


def _create(services, uid: str, name: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(uid, f"创建:{uid}", name, "男", (15, 17), "")
        )
    )


def test_challenge_creates_pending_war_in_current_feature(services) -> None:
    a, b = "P:宗战甲", "P:宗战乙"
    _create(services, a, "宗战甲")
    _create(services, b, "宗战乙")
    asyncio.run(services.core.sect.create(a, "建甲", "宗战甲宗", (15, 17)))
    asyncio.run(services.core.sect.create(b, "建乙", "宗战乙宗", (15, 17)))
    asyncio.run(services.core.sect.assemble(a, "同行甲"))
    asyncio.run(services.core.sect.assemble(b, "同行乙"))

    view = asyncio.run(
        services.features.zongmen_zhan.challenge(a, "宗战乙宗", "约战")
    )
    assert view.status == "待应战"
    current = asyncio.run(services.features.zongmen_zhan.current(a, "查看"))
    assert current.war_id == view.war_id
