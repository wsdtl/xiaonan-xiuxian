"""判据 宗门-105｜灵田灵脉

域：宗门 / 资源生产
规则来源：灵田产灵植、灵脉产灵石与灵矿，按周期累计轮数，只有宗主在本宗园区能收取（data/玩法/宗门/灵田、灵脉）
判什么：首次收取建状态；过一个周期产一轮并进宗主背包/灵石；选定地形生效；非宗主被拒；同请求重放不重复发。
不判什么：不判具体产量区间、品级与倍率。
覆盖：game/core/sect_production/、data/玩法/宗门/灵田/、data/玩法/宗门/灵脉/
反例：没宗主也能收；同一请求收两次拿两份。
"""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from game.core.location import SpaceChangeCommand
from game.core.sect_production import SectProductionError

COVERS = (
    "game/core/sect_production/",
    "data/玩法/宗门/灵田/",
    "data/玩法/宗门/灵脉/",
)
ALWAYS = False
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
TERRAIN = "灵植-草甸"


def _user() -> str:
    return uuid.uuid4().hex


async def _member(services) -> tuple[str, str]:
    user = _user()
    await services.features.chuangjian_renwu.create_from_text(
        user, f"create-{user}", "男", default_name="园主" + user[:4]
    )
    snapshot = await services.core.sect.create(
        user, f"sect-{user}", "灵园宗" + user[:4], (0, 0)
    )
    await services.core.location.change_space(
        SpaceChangeCommand(user, f"space-{user}", (user,), "芥子空间", snapshot.space_id)
    )
    return user, snapshot.sect_id


async def _stacks(services, user: str, content_id: str) -> int:
    stacks = await services.core.asset.inventory_stacks(user, content_id)
    return sum(stack.quantity for stack in stacks)


async def _field_flow(services) -> None:
    leader, _sect_id = await _member(services)
    disciple = _user()
    await services.features.chuangjian_renwu.create_from_text(
        disciple, f"create-{disciple}", "女", default_name="帮手" + disciple[:4]
    )
    await services.core.sect.invite(leader, disciple, f"invite-{leader}")
    await services.core.sect.accept(disciple, f"accept-{disciple}")
    await services.core.location.change_space(
        SpaceChangeCommand(
            disciple, f"space-{disciple}", (disciple,), "芥子空间",
            (await services.core.sect.membership(disciple)).sect_id,
        )
    )

    production = services.core.sect_production
    asset = services.core.asset
    first = await production.collect("灵田", leader, f"start-{leader}", now=T0)
    assert first.newly_started is True
    assert first.settled_cycles == 0
    period = first.view.facility.period_seconds
    assert period > 0

    t1 = T0 + timedelta(seconds=period)
    second = await production.collect("灵田", leader, f"grow-{leader}", now=t1)
    assert second.settled_cycles == 1
    assert second.outputs
    assert all(output.category == "灵植" for output in second.outputs)
    for output in second.outputs:
        assert await _stacks(services, leader, output.content_id) >= output.quantity

    chosen = await production.select_terrain(
        "灵田", leader, f"terrain-{leader}", TERRAIN, now=t1
    )
    assert chosen.view.terrain == TERRAIN

    with pytest.raises(SectProductionError):
        await production.collect(
            "灵田", disciple, f"grow-{disciple}", now=t1 + timedelta(seconds=period)
        )

    t2 = t1 + timedelta(seconds=period)
    third = await production.collect("灵田", leader, f"grow2-{leader}", now=t2)
    assert third.settled_cycles == 1
    before = {
        output.content_id: await _stacks(services, leader, output.content_id)
        for output in third.outputs
    }
    again = await production.collect("灵田", leader, f"grow2-{leader}", now=t2)
    assert again.settled_cycles == third.settled_cycles
    assert again.outputs == third.outputs
    assert again.replayed is True
    after = {
        output.content_id: await _stacks(services, leader, output.content_id)
        for output in third.outputs
    }
    assert after == before


def test_terrain_production_and_replay(services) -> None:
    asyncio.run(_field_flow(services))


async def _vein_flow(services) -> None:
    leader, _sect_id = await _member(services)
    production = services.core.sect_production
    asset = services.core.asset
    first = await production.collect("灵脉", leader, f"start-{leader}", now=T0)
    assert first.newly_started is True
    period = first.view.facility.period_seconds
    stones_before = await asset.spirit_stone_balance(leader)

    second = await production.collect(
        "灵脉", leader, f"mine-{leader}", now=T0 + timedelta(seconds=period)
    )
    assert second.settled_cycles == 1
    assert second.spirit_stones > 0
    assert await asset.spirit_stone_balance(leader) == (
        stones_before + second.spirit_stones
    )
    assert any(output.category == "灵矿" for output in second.outputs)


def test_vein_produces_stones_and_ore(services) -> None:
    asyncio.run(_vein_flow(services))
