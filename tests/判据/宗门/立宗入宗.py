"""判据 宗门-101｜立宗入宗

域：宗门 / 成员与职衔
规则来源：宗主一人开宗；邀约由宗主或长老发出，入宗后按入宗顺序排位（data/玩法/宗门/宗门事务/规则）
判什么：立宗写宗主与芥子空间；邀约→入宗写弟子与入宗顺序；成员数与贡献等级随成员变化；宗主不能直接退宗。
不判什么：不判贡献怎么赚、不判借阅与设施。
覆盖：game/core/sect/、data/玩法/宗门/宗门事务/
反例：入宗后成员数还是 1，或宗主能直接退宗。
"""
import asyncio
import uuid

import pytest

from game.core.sect import SectConflictError

COVERS = ("game/core/sect/", "data/玩法/宗门/宗门事务/")
ALWAYS = False
LEADER = "宗主"
DISCIPLE = "弟子"


def _user() -> str:
    return uuid.uuid4().hex


async def _character(services, user: str, name: str) -> None:
    await services.features.chuangjian_renwu.create_from_text(
        user, f"create-{user}", "男", default_name=name
    )


async def _flow(services) -> None:
    leader, disciple = _user(), _user()
    tag = leader[:4]
    await _character(services, leader, "宗主" + tag)
    await _character(services, disciple, "弟子" + tag)
    sect = services.core.sect

    snapshot = await sect.create(leader, f"sect-{leader}", "青云宗" + tag, (12, 34))
    assert snapshot.name == "青云宗" + tag
    assert snapshot.leader_user_id == leader
    assert snapshot.anchor_xy == (12, 34)
    assert snapshot.space_name.endswith("芥子空间")

    first = await sect.membership(leader)
    assert first is not None
    assert (first.role, first.join_order) == (LEADER, 1)

    invitation = await sect.invite(leader, disciple, f"invite-{leader}")
    assert invitation.sect_id == snapshot.sect_id
    assert invitation.target_user_id == disciple
    assert not invitation.expired

    await sect.accept(disciple, f"accept-{disciple}")
    second = await sect.membership(disciple)
    assert second is not None
    assert (second.role, second.join_order) == (DISCIPLE, 2)
    assert len(await sect.members(snapshot.sect_id)) == 2

    progress = await services.core.sect_progress.snapshot(snapshot.sect_id)
    assert (progress.level, progress.total_contribution) == (1, 0)
    assert progress.maximum_level == 20

    await sect.leave(disciple, f"leave-{disciple}")
    assert await sect.membership(disciple) is None
    assert len(await sect.members(snapshot.sect_id)) == 1


def test_create_invite_accept_and_leave(services) -> None:
    asyncio.run(_flow(services))


async def _conflicts(services) -> None:
    leader, other = _user(), _user()
    tag = leader[:4]
    await _character(services, leader, "宗主" + tag)
    await _character(services, other, "客卿" + tag)
    sect = services.core.sect
    snapshot = await sect.create(leader, f"sect-{leader}", "同名宗" + tag, (0, 0))

    with pytest.raises(SectConflictError) as already:
        await sect.create(leader, f"again-{leader}", "别宗" + tag, (0, 0))
    assert already.value.code == "already_member"

    with pytest.raises(SectConflictError) as named:
        await sect.create(other, f"dup-{other}", "同名宗" + tag, (0, 0))
    assert named.value.code == "name_occupied"

    await sect.invite(leader, other, f"invite-{leader}")
    await sect.accept(other, f"accept-{other}")
    stranger = _user()
    with pytest.raises(SectConflictError) as officer:
        await sect.invite(other, stranger, f"invite2-{other}")
    assert officer.value.code == "not_officer"

    with pytest.raises(SectConflictError) as leaving:
        await sect.leave(leader, f"leave-{leader}")
    assert leaving.value.code == "leader_cannot_leave"
    assert await sect.sect(snapshot.sect_id) is not None


def test_conflicts_keep_sect_intact(services) -> None:
    asyncio.run(_conflicts(services))
