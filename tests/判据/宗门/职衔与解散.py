"""判据 宗门-104｜职衔与解散

域：宗门 / 成员管理
规则来源：宗主任命与罢免长老、逐长老要先罢免、解散清空成员并清除借阅（data/玩法/宗门/宗门事务、藏经阁.借阅.失效条件）
判什么：任命长老与重复任命的冲突码；逐长老被挡回；逐人后成员减少；解散后宗门消失、全员关系清空、借阅还原。
不判什么：不判宗主转让与同行队伍。
覆盖：game/core/sect/、game/features/zongmen/、game/core/sect_library/
反例：不罢免就逐长老；解散后借来的功法还留在槽里。
"""
import asyncio
import uuid

import pytest

from game.core.asset import CultivationAcquisition
from game.core.database import StateAddress, TransactionCommand
from game.core.location import SpaceChangeCommand
from game.features.zongmen import SectFeatureError

COVERS = (
    "game/core/sect/",
    "game/features/zongmen/",
    "game/core/sect_library/",
)
ALWAYS = False
ELDER = "长老"
DISCIPLE = "弟子"
TECHNIQUE_A = "400101"
TECHNIQUE_B = "400102"


def _user() -> str:
    return uuid.uuid4().hex


async def _character(services, user: str, name: str) -> None:
    await services.features.chuangjian_renwu.create_from_text(
        user, f"create-{user}", "男", default_name=name
    )


async def _sect(services, leader: str, members: tuple[str, ...]):
    sect = services.core.sect
    snapshot = await sect.create(leader, f"sect-{leader}", "执事宗" + leader[:4], (0, 0))
    for member in members:
        await sect.invite(leader, member, f"invite-{leader}-{member[:4]}")
        await sect.accept(member, f"accept-{member}")
    return snapshot


async def _grant(services, user: str, content_id: str) -> None:
    plan = await services.core.asset.plan_cultivation_acquisitions(
        user, [CultivationAcquisition("功法", content_id, "01")]
    )
    await services.core.database.commit(
        TransactionCommand(user, f"grant-{user}", "测试取得功法", plan.operations, {})
    )


async def _equip(services, user: str, content_id: str) -> None:
    plan = await services.core.character.plan_equip(
        user, category="功法", content_id=content_id, grade_id="01", slot=1
    )
    operations = (
        (plan.operation,)
        if plan.reserve_operation is None
        else (plan.operation, plan.reserve_operation)
    )
    await services.core.database.commit(
        TransactionCommand(user, f"equip-{user}", "测试装配", operations, {})
    )


async def _enter_space(services, user: str, space_id: str) -> None:
    await services.core.location.change_space(
        SpaceChangeCommand(user, f"space-{user}", (user,), "芥子空间", space_id)
    )


async def _slot_one(services, user: str) -> dict:
    snapshot = await services.core.database.get(
        StateAddress(user, "cultivation", "main")
    )
    return dict(snapshot.value["功法"][0])


async def _roles_flow(services) -> None:
    leader, disciple, third = _user(), _user(), _user()
    for user, prefix in ((leader, "宗主"), (disciple, "弟子"), (third, "客卿")):
        await _character(services, user, prefix + user[:4])
    snapshot = await _sect(services, leader, (disciple, third))
    sect = services.core.sect
    zongmen = services.features.zongmen

    await zongmen.appoint_elder(leader, disciple, f"elder-{leader}")
    elder = await sect.membership(disciple)
    assert elder is not None and elder.role == ELDER

    with pytest.raises(SectFeatureError) as duplicate:
        await zongmen.appoint_elder(leader, disciple, f"elder2-{leader}")
    assert duplicate.value.code == "target_not_disciple"

    with pytest.raises(SectFeatureError) as blocked:
        await zongmen.kick(leader, disciple, f"kick-{leader}")
    assert blocked.value.code == "elder_must_be_removed_first"

    await zongmen.remove_elder(leader, disciple, f"remove-{leader}")
    restored = await sect.membership(disciple)
    assert restored is not None and restored.role == DISCIPLE

    with pytest.raises(SectFeatureError) as officer:
        await zongmen.kick(disciple, third, f"kick2-{disciple}")
    assert officer.value.code == "not_officer"

    await zongmen.kick(leader, third, f"kick3-{leader}")
    assert await sect.membership(third) is None
    assert len(await sect.members(snapshot.sect_id)) == 2

    with pytest.raises(SectFeatureError) as leader_kick:
        await zongmen.kick(leader, leader, f"kick4-{leader}")
    assert leader_kick.value.code == "cannot_remove_leader"


def test_roles_and_kick_rules(services) -> None:
    asyncio.run(_roles_flow(services))


async def _disband_flow(services) -> None:
    leader, disciple = _user(), _user()
    await _character(services, leader, "宗主" + leader[:4])
    await _character(services, disciple, "弟子" + disciple[:4])
    snapshot = await _sect(services, leader, (disciple,))
    await _grant(services, leader, TECHNIQUE_A)
    await _grant(services, disciple, TECHNIQUE_B)
    await _equip(services, disciple, TECHNIQUE_B)
    await _enter_space(services, leader, snapshot.space_id)
    await _enter_space(services, disciple, snapshot.space_id)

    await services.features.zongmen_cangjing.borrow(
        disciple, f"borrow-{disciple}", TECHNIQUE_A, 1
    )
    borrowed = await _slot_one(services, disciple)
    assert "藏经阁借阅" in borrowed

    await services.features.zongmen.disband(leader, f"disband-{leader}")
    sect = services.core.sect
    assert await sect.sect(snapshot.sect_id) is None
    assert await sect.membership(leader) is None
    assert await sect.membership(disciple) is None
    restored = await _slot_one(services, disciple)
    assert restored["编号"] == TECHNIQUE_B
    assert "藏经阁借阅" not in restored


def test_disband_clears_members_and_borrowings(services) -> None:
    asyncio.run(_disband_flow(services))
