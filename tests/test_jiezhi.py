"""宗门芥子空间：任意地点进入、无坐标、离开归位。"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand


def test_sect_space_entry_and_leave(services) -> None:
    user_id = "P:空间甲"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "创建:空间甲", "空间甲", "男", (21, 22), "")
        )
    )
    asyncio.run(
        services.features.zongmen.create(user_id, "建:空间甲", "空间宗")
    )
    before = asyncio.run(services.core.location.current(user_id))
    entered = asyncio.run(
        services.features.jiezhi.enter(user_id, "进入:空间甲")
    )
    assert entered.action == "进入"
    inside = asyncio.run(services.core.location.current(user_id))
    assert inside.space_type == "芥子空间"
    assert inside.space_id == "空间宗"
    view = asyncio.run(services.features.jiezhi.view(user_id))
    assert view.sect_name == "空间宗"
    assert any(item.name == "藏经阁" for item in view.buildings)
    asyncio.run(services.features.jiezhi.leave(user_id, "离开:空间甲"))
    after = asyncio.run(services.core.location.current(user_id))
    assert after.space_type == "地表"
    assert after.xy == before.xy
