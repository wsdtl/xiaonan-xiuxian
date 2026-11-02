"""宗门战不再需要押注，约战只写战书。"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand


def _create(services, uid: str, name: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(uid, f"创建:{uid}", name, "男", (15, 17), "")
        )
    )


def test_challenge_without_wager_creates_pending_war(services) -> None:
    a, b = "P:原子甲", "P:原子乙"
    _create(services, a, "原子甲宗")
    _create(services, b, "原子乙宗")
    asyncio.run(services.core.sect.create(a, "建甲", "原子甲宗", (15, 17)))
    asyncio.run(services.core.sect.create(b, "建乙", "原子乙宗", (15, 17)))
    asyncio.run(services.core.sect.assemble(a, "同行甲"))
    asyncio.run(services.core.sect.assemble(b, "同行乙"))
    value = asyncio.run(services.core.sect_war.challenge(a, "原子乙宗", "约战"))
    assert value.status == "待应战"
    assert value.attacker_count == 0
    assert value.defender_count == 0
    current = asyncio.run(services.core.sect_war.current(a, "查看"))
    assert current.status == "待应战"
