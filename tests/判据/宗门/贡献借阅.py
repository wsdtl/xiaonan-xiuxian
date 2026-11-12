"""判据 宗门-102｜贡献与借阅

域：宗门 / 贡献与藏经阁
规则来源：宗门等级按当前成员贡献即时聚合；藏经阁只借使用权，退出宗门后还原原功法（data/玩法/宗门/宗门事务、藏经阁）
判什么：成员贡献相加决定等级，退宗后回落；借阅写入功法槽并记下原功法，退宗后槽位还原；非成员不能用藏经阁。
不判什么：不判贡献怎么赚（捐炼与设施另行判据）、不判具体阈值数值。
覆盖：game/core/sect_progress/、game/core/sect_library/、game/core/character/、game/features/zongmen_cangjing/
反例：等级写死在宗门状态；退宗后借来的功法还留在槽里。
"""
import asyncio
import uuid

import pytest

from game.core.asset import CultivationAcquisition
from game.core.database import StateAddress, TransactionCommand
from game.core.location import SpaceChangeCommand
from game.features.zongmen_cangjing import CangjingFeatureError

COVERS = (
    "game/core/sect_progress/",
    "game/core/sect_library/",
    "game/features/zongmen_cangjing/",
    "data/玩法/宗门/藏经阁/",
)
ALWAYS = False
TECHNIQUE_A = "400101"
TECHNIQUE_B = "400102"
GRADE = "01"


def _user() -> str:
    return uuid.uuid4().hex


async def _character(services, user: str, name: str) -> None:
    await services.features.chuangjian_renwu.create_from_text(
        user, f"create-{user}", "男", default_name=name
    )


async def _sect(services, leader: str, disciple: str):
    sect = services.core.sect
    snapshot = await sect.create(leader, f"sect-{leader}", "藏经宗" + leader[:4], (0, 0))
    await sect.invite(leader, disciple, f"invite-{leader}")
    await sect.accept(disciple, f"accept-{disciple}")
    return snapshot


async def _grant(services, user: str, content_ids: tuple[str, ...]) -> None:
    plan = await services.core.asset.plan_cultivation_acquisitions(
        user, [CultivationAcquisition("功法", content_id, GRADE) for content_id in content_ids]
    )
    await services.core.database.commit(
        TransactionCommand(
            user, f"grant-{user}-{len(content_ids)}", "测试取得功法", plan.operations, {}
        )
    )


async def _contribute(services, user: str, delta: int) -> None:
    plan = await services.core.character.plan_contribution_change(user, delta=delta)
    await services.core.database.commit(
        TransactionCommand(
            user, f"contribute-{user}-{delta}", "测试贡献", (plan.operation,), {}
        )
    )


async def _equip(services, user: str, content_id: str, slot: int = 1) -> None:
    plan = await services.core.character.plan_equip(
        user, category="功法", content_id=content_id, grade_id=GRADE, slot=slot
    )
    operations = (
        (plan.operation,)
        if plan.reserve_operation is None
        else (plan.operation, plan.reserve_operation)
    )
    await services.core.database.commit(
        TransactionCommand(
            user, f"equip-{user}-{content_id}", "测试装配", operations, {}
        )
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


async def _contribution_flow(services) -> None:
    leader, disciple = _user(), _user()
    await _character(services, leader, "宗主" + leader[:4])
    await _character(services, disciple, "弟子" + disciple[:4])
    snapshot = await _sect(services, leader, disciple)

    progress = services.core.sect_progress
    before = await progress.snapshot(snapshot.sect_id)
    assert (before.level, before.total_contribution) == (1, 0)

    await _contribute(services, leader, 250)
    await _contribute(services, disciple, 250)
    together = await progress.snapshot(snapshot.sect_id)
    assert together.total_contribution == 500
    assert together.level > before.level

    await services.features.zongmen.leave(disciple, f"leave-{disciple}")
    alone = await progress.snapshot(snapshot.sect_id)
    assert alone.total_contribution == 250
    assert alone.level == before.level


def test_contribution_aggregates_and_drops_on_leave(services) -> None:
    asyncio.run(_contribution_flow(services))


async def _borrow_flow(services) -> None:
    leader, disciple = _user(), _user()
    await _character(services, leader, "宗主" + leader[:4])
    await _character(services, disciple, "弟子" + disciple[:4])
    snapshot = await _sect(services, leader, disciple)
    await _grant(services, leader, (TECHNIQUE_A,))
    await _grant(services, disciple, (TECHNIQUE_B,))
    await _equip(services, disciple, TECHNIQUE_B)

    cangjing = services.features.zongmen_cangjing
    with pytest.raises(CangjingFeatureError):
        await cangjing.page(disciple)

    await _enter_space(services, leader, snapshot.space_id)
    await _enter_space(services, disciple, snapshot.space_id)
    page = await cangjing.page(disciple)
    offered = {entry.content_id for entry in page.entries}
    assert {TECHNIQUE_A, TECHNIQUE_B} <= offered

    result = await cangjing.borrow(
        disciple, f"borrow-{disciple}", TECHNIQUE_A, 1
    )
    assert result.slot == 1
    assert result.technique.content_id == TECHNIQUE_A
    borrowed = await _slot_one(services, disciple)
    assert borrowed["编号"] == TECHNIQUE_A
    marker = dict(borrowed["藏经阁借阅"])
    assert marker["宗门编号"] == snapshot.sect_id
    assert dict(marker["原功法"])["编号"] == TECHNIQUE_B

    await services.features.zongmen.leave(disciple, f"leave-{disciple}")
    restored = await _slot_one(services, disciple)
    assert restored["编号"] == TECHNIQUE_B
    assert "藏经阁借阅" not in restored


def test_borrow_writes_slot_and_leave_restores(services) -> None:
    asyncio.run(_borrow_flow(services))
