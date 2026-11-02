"""宗门不再依赖宗门园区坐标；空间建筑在芥子空间内使用。"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand


def _create(services, user_id: str, name: str, xy: tuple[int, int]) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, f"create-{user_id}", name, "男", xy, "")
        )
    )


def test_sect_can_be_created_anywhere_on_surface(services) -> None:
    _create(services, "sect-elsewhere", "寻宗者", (21, 22))
    result = asyncio.run(
        services.features.zongmen.create("sect-elsewhere", "sect-create", "别处宗")
    )
    assert result.page.page == "宗主"
    assert result.page.space_id == "别处宗"


def test_spirit_vein_can_select_terrain_inside_space(services) -> None:
    _create(services, "lingmai-owner", "矿脉主", (15, 16))
    asyncio.run(
        services.features.zongmen.create("lingmai-owner", "lingmai-sect", "矿脉宗")
    )
    asyncio.run(services.features.jiezhi.enter("lingmai-owner", "进空间"))
    asyncio.run(
        services.features.zongmen_shengchan.start(
            "灵脉", "lingmai-owner", "lingmai-start"
        )
    )
    view = asyncio.run(
        services.features.zongmen_shengchan.select_terrain(
            "灵脉", "lingmai-owner", "lingmai-terrain", "灵矿-溪谷"
        )
    )
    assert view.terrain == "灵矿-溪谷"


def test_non_member_park_panel_has_no_sect_buildings(services) -> None:
    _create(services, "park-visitor", "游客甲", (15, 16))
    actions = asyncio.run(
        services.features.weizhi.current_location_actions("park-visitor")
    )
    labels = {action.label for action in actions}
    assert "宗门事务" not in labels
    assert "藏经阁" not in labels
    assert "采药" not in labels
    assert "采矿" not in labels
