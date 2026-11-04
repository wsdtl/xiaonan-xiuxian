"""判据 迁移-008｜灵脉产出

域：玩法/宗门
规则来源：当前代码行为与该领域测试
判什么：灵脉产出只给宗主个人，不进宗门仓库。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：灵脉产出规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from game.core.character.contracts import CharacterCreateCommand


def test_spirit_vein_output_goes_to_leader(services) -> None:
    user_id = "P:灵脉宗主"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "创建:灵脉", "灵脉宗主", "男", (15, 16), "")
        )
    )
    sect = asyncio.run(
        services.core.sect.create(user_id, "建灵脉", "灵脉宗", (15, 16))
    )
    asyncio.run(services.features.jiezhi.enter(user_id, "进空间"))
    before = asyncio.run(services.core.asset.spirit_stone_balance(user_id))
    initial = asyncio.run(
        services.core.sect_production.collect("灵脉", user_id, "灵脉开启")
    )
    facility = next(
        item
        for item in services.core.sect_production.status().facilities
        if item.kind == "灵脉"
    )
    later = datetime.now(timezone.utc) + timedelta(
        seconds=facility.period_seconds * 2 + 60
    )
    gained = asyncio.run(
        services.core.sect_production.collect(
            "灵脉", user_id, "灵脉收取", now=later
        )
    )
    after = asyncio.run(services.core.asset.spirit_stone_balance(user_id))
    assert gained.spirit_stones > 0
    assert after == before + gained.spirit_stones
    assert gained.spirit_stones_after == after
    assert sect.sect_id
    assert initial.view.facility.kind == "灵脉"

COVERS = (
    "game/core/character/",
)
ALWAYS = False
