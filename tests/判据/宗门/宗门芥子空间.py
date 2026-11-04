"""判据 宗门-001｜宗门芥子空间

域：宗门
规则来源：宗门芥子空间与空间守卫的当前行为
判什么：任意地表地点可建宗并进入宗门芥子空间；进入/离开归位；同空间附近忽略地表坐标；整队入园时外宗成员落到开辟坐标；宗门建筑命令在空间外自动进入。
不判什么：不判宗门经营数值、宗门战与页面文案。
覆盖：见 COVERS。
反例：宗门仍依赖园区坐标，或空间进出/附近/整队/守卫任一失真。
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import game.app as app_module
from game.core.character.contracts import CharacterCreateCommand
from game.cmd.space_guard import _space_guard
from launch.adapter.command_guard import CommandGuardContext

COVERS = (
    "game/core/character/",
    "game/core/location/",
    "game/core/sect/",
    "game/core/team/",
    "game/features/jiezhi/",
    "game/features/zongmen/",
    "game/cmd/space_guard.py",
    "launch/adapter/command_guard.py",
)
ALWAYS = False


def _create(services, user_id: str, name: str, xy: tuple[int, int] = (21, 22)) -> None:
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
    assert result.page.space_id != "别处宗"
    assert result.page.space_name == "别处宗·芥子空间"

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

def test_sect_space_entry_and_leave(services) -> None:
    user_id = "P:空间甲"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "创建:空间甲", "空间甲", "男", (21, 22), "")
        )
    )
    page = asyncio.run(
        services.features.zongmen.create(user_id, "建:空间甲", "空间宗")
    ).page
    before = asyncio.run(services.core.location.current(user_id))
    entered = asyncio.run(
        services.features.jiezhi.enter(user_id, "进入:空间甲")
    )
    assert entered.action == "进入"
    inside = asyncio.run(services.core.location.current(user_id))
    assert inside.space_type == "芥子空间"
    assert inside.space_id == page.space_id
    assert inside.space_id != "空间宗"
    view = asyncio.run(services.features.jiezhi.view(user_id))
    assert view.sect_name == "空间宗"
    assert view.space_name == page.space_name
    assert any(item.name == "藏经阁" for item in view.buildings)
    asyncio.run(services.features.jiezhi.leave(user_id, "离开:空间甲"))
    after = asyncio.run(services.core.location.current(user_id))
    assert after.space_type == "地表"
    assert after.xy == before.xy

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

def test_sect_command_guard_auto_enters(services) -> None:
    user_id = "P:守卫甲"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "创建:守卫甲", "守卫甲", "男", (21, 22), "")
        )
    )
    page = asyncio.run(
        services.features.zongmen.create(user_id, "建:守卫甲", "守卫宗")
    ).page
    old = app_module._services
    app_module._services = services
    try:
        context = CommandGuardContext(
            message_context=SimpleNamespace(
                user_id=user_id,
                request_id="guard",
                command="藏经阁",
                message="",
            ),
            command_metadata={"space": "宗门"},
        )
        decision = asyncio.run(_space_guard(context))
    finally:
        app_module._services = old
    assert not decision.blocked
    location = asyncio.run(services.core.location.current(user_id))
    assert location.space_type == "芥子空间"
    assert location.space_id == page.space_id
    assert location.space_id != "守卫宗"
