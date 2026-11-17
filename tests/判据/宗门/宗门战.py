"""判据 宗门-106｜宗门战

域：宗门 / 宗门战
规则来源：双方宗主召集同行后才能开战；应战即锁定名单，到点按战果结算并留下可分享战报（data/玩法/宗门/宗门战）
判什么：没同行不能下战书；挑战→应战的状态与人数；到点结算出胜方与战报；战报按编号可读且只结算一次；人物与道侣战果的任一三资源字段缺失时拒绝结算。
不判什么：不判战斗数值、配阵与胜率。
覆盖：game/core/sect_war/、data/玩法/宗门/宗门战/
反例：没召集同行也能开战；到点了还停在战斗中。
"""
import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

import game.core.sect_war.service as war_module
from game.core.sect_war import SectWarError

COVERS = ("game/core/sect_war/", "data/玩法/宗门/宗门战/")
ALWAYS = False
WINNERS = {"left", "right", "平局"}


def _user() -> str:
    return uuid.uuid4().hex


async def _sect(services, prefix: str):
    user = _user()
    await services.features.chuangjian_renwu.create_from_text(
        user, f"create-{user}", "男", default_name=prefix + user[:4]
    )
    snapshot = await services.core.sect.create(
        user, f"sect-{user}", prefix + "宗" + user[:4], (0, 0)
    )
    return user, snapshot


async def _flow(services, monkeypatch) -> None:
    attacker, attacker_sect = await _sect(services, "天罡")
    defender, defender_sect = await _sect(services, "地煞")
    sect = services.core.sect
    await sect.assemble(attacker, f"follow-{attacker}")
    await sect.assemble(defender, f"follow-{defender}")

    war = services.core.sect_war
    challenge = await war.challenge(
        attacker, defender_sect.name, f"challenge-{attacker}"
    )
    assert challenge.status == "待应战"
    assert challenge.attacker_sect_id == attacker_sect.sect_id
    assert challenge.defender_sect_id == defender_sect.sect_id

    started = await war.accept_and_start(defender, f"accept-{defender}")
    assert started.status == "战斗中"
    assert (started.attacker_count, started.defender_count) == (1, 1)
    assert started.ends_at is not None
    remaining = (started.ends_at - datetime.now(timezone.utc)).total_seconds()
    assert abs(remaining - war.status().seconds) < 10

    settled_at = started.ends_at + timedelta(seconds=1)
    monkeypatch.setattr(war_module, "_now", lambda: settled_at)
    settled = await war.current(attacker, f"settle-{attacker}")
    assert settled.status == "已结算"
    assert settled.winner in WINNERS
    assert settled.report_id

    report = await war.report(settled.war_id)
    assert report is not None
    body, version = report
    assert version >= 1
    assert body["events"]
    assert body["participants"]

    again = await war.view(attacker, settled.war_id)
    assert again.status == "已结算"
    assert again.report_id == settled.report_id


def test_war_from_challenge_to_report(services, monkeypatch) -> None:
    asyncio.run(_flow(services, monkeypatch))


async def _no_follow(services) -> None:
    attacker, _attacker_sect = await _sect(services, "孤星")
    _defender, defender_sect = await _sect(services, "浮云")
    war = services.core.sect_war
    with pytest.raises(SectWarError) as blocked:
        await war.challenge(attacker, defender_sect.name, f"challenge-{attacker}")
    assert blocked.value.code == "follow_required"


def test_war_requires_follow_group(services) -> None:
    asyncio.run(_no_follow(services))


@pytest.mark.parametrize("resource", ("血气", "神魂", "精神"))
@pytest.mark.parametrize("companion", (False, True))
def test_war_requires_complete_resource_facts(services, monkeypatch, resource, companion):
    """人物与道侣战果的任一资源缺失时拒绝结算，不修改资产或共享战书。"""
    async def run():
        attacker, _ = await _sect(services, "完整")
        defender, defender_sect = await _sect(services, "事实")
        core = services.core
        await core.sect.assemble(attacker, "follow")
        await core.sect.assemble(defender, "follow")
        war = core.sect_war
        challenge = await war.challenge(attacker, defender_sect.name, "challenge")
        started = await war.accept_and_start(defender, "accept")
        monkeypatch.setattr(war_module, "_now", lambda: started.ends_at + timedelta(seconds=1))
        record = await core.database.get_shared_entity("宗门战", challenge.war_id)
        value = dict(record.value)
        row = dict(next(iter(value["战果"].values())))
        row["道侣"] = companion
        row.pop(resource)
        value["战果"] = {"缺失资源": row}
        before = await core.database.list_for_user(attacker)
        with pytest.raises(KeyError, match=resource):
            await war._settle(attacker, "incomplete", replace(record, value=value))
        assert await core.database.list_for_user(attacker) == before
        assert await core.database.get_shared_entity("宗门战", challenge.war_id) == record
        assert await core.database.committed_transaction(attacker, "incomplete") is None
    asyncio.run(run())
