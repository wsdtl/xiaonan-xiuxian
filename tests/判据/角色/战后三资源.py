"""判据 角色-155｜战后三资源

域：角色 / 道侣 / 探险 / 宗门战 / 闭关
规则来源：三资源完整结算，持久资源按常驻上限截断，闭关三资源按配置恢复。
判什么：两类角色的绝对/增量结算与常驻上限；探险六场及提前结算重放；宗门战、闭关真实结算。
不判什么：不判自然战斗数值；战果控制仅用于稳定观测结算管线。
覆盖：见 COVERS。
反例：战报神魂已损耗，落库仍满；道侣闭关只恢复两种资源。
"""
import asyncio
import hashlib
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.companion.service import _instance_value
from game.core.database import StateAddress, StateMutation, TransactionCommand
from game.core.exploration import ExplorationStartCommand
from game.core.retreat.contracts import RetreatStartCommand
import game.core.sect_war.service as war_module

COVERS = ("game/core/character/", "game/core/companion/", "game/core/exploration/", "game/core/sect_war/", "game/core/retreat/")
ALWAYS = False


async def _create(core, uid, companion=True):
    digest = hashlib.sha256(uid.encode()).hexdigest()[:8]
    name = "核对" + "".join(chr(ord("甲") + int(c, 16)) for c in digest)
    await core.character.create(CharacterCreateCommand(uid, "create-" + uid, name, "男", (15, 17), ""))
    if companion:
        cid = "500011"
        definition = core.companion.definition(cid)
        value = _instance_value(core.companion._new_instance(definition, None), core.forging)
        await core.database.commit(TransactionCommand(uid, "seed-" + uid, "测试", (
            StateMutation(uid, "companion_instance", cid, value, 0),
            StateMutation(uid, "companion_active", "main", {"道侣编号": cid}, 0),
            StateMutation(uid, "companion_relation", cid, {"当前好感": 100, "首次圆满时间": None,
                "首次邀约时间": datetime.now(timezone.utc).isoformat(), "赠礼累计": {}}, 0),
        ), {}))


async def _commit(core, uid, operations, request):
    return await core.database.commit(TransactionCommand(uid, request, "测试", tuple(operations), {}))


def test_absolute_delta_caps_and_persisted_soul(services, monkeypatch):
    core = services.core
    uid = "resource-caps"
    asyncio.run(_create(core, uid))
    monkeypatch.setattr(core.bloodline, "bloodline_fixed", lambda dna: {
        "血气上限": 40, "神魂上限": 50, "精神上限": 60})
    async def run():
        for service, companion in ((core.character, False), (core.companion, True)):
            spec = await service.combatant(uid)
            plan = await service.plan_battle_settlement(uid, health=1e6, soul=1e6, spirit=1e6)
            await _commit(core, uid, (plan.operation,) if companion else plan.operations, "caps-" + str(companion))
            read = await core.companion.active_instance(uid) if companion else await core.character.profile(uid)
            resources = read.instance.resources if companion else dict(read.resources)
            for name in ("血气", "神魂", "精神"):
                assert resources[name] == pytest.approx(spec.attributes[name + "上限"])
            delta = await service.plan_battle_delta(uid, health_delta=-7, soul_delta=-11, spirit_delta=-13)
            await _commit(core, uid, (delta.operation,) if companion else delta.operations, "delta-" + str(companion))
            read = await core.companion.active_instance(uid) if companion else await core.character.profile(uid)
            resources = read.instance.resources if companion else dict(read.resources)
            assert resources["神魂"] == pytest.approx(spec.attributes["神魂上限"] - 11)
            assert delta.soul == resources["神魂"]
    asyncio.run(run())


@pytest.mark.parametrize("completed", (0, 1, 6))
def test_exploration_soul_prefix_and_replay(services, monkeypatch, completed):
    core = services.core
    uid = "soul-prefix-" + str(completed)
    asyncio.run(_create(core, uid))
    execute = core.combat.execute
    initial = {s.id: s.soul for s in (asyncio.run(core.character.combatant(uid)),
                                     asyncio.run(core.companion.combatant(uid)))}
    calls = []
    async def win(request):
        calls.append({s.id: s.soul for s in request.left_team})
        left = tuple(replace(s, attributes={**s.attributes, "力量": 1e9, "速度": 100000}) for s in request.left_team)
        right = tuple(replace(s, health=1, soul=1, attributes={**s.attributes, "速度": 1}) for s in request.right_team)
        result = await execute(replace(request, left_team=left, right_team=right))
        original = {s.id: s for s in request.left_team}
        rows = tuple(replace(r, soul=original[r.id].soul - 3, health=original[r.id].health,
                             spirit=original[r.id].spirit) for r in result.left_results)
        return replace(result, left=rows[0], left_team=rows)
    monkeypatch.setattr(core.combat, "execute", win)
    started = asyncio.run(core.exploration.start(ExplorationStartCommand(uid, "start-" + uid, (uid,), seed=9)))
    assert len(calls) == 6
    for index, observed in enumerate(calls):
        assert observed == pytest.approx({key: value - 3 * index for key, value in initial.items()})
    player_id = asyncio.run(core.character.combatant(uid)).id
    assert dict(asyncio.run(core.character.profile(uid)).resources)["神魂"] == initial[player_id]
    now = started.started_at + timedelta(seconds=120 * completed)
    settled = asyncio.run(core.exploration.settle(uid, "settle-" + uid, now=now))
    player = asyncio.run(core.character.profile(uid))
    companion = asyncio.run(core.companion.active_instance(uid)).instance
    assert dict(player.resources)["神魂"] == initial[player_id] - 3 * completed
    assert companion.resources["神魂"] == initial[f"companion:{uid}:500011"] - 3 * completed
    before = asyncio.run(core.database.get(StateAddress(uid, "character", "main")))
    assert asyncio.run(core.exploration.settle(uid, "settle-" + uid, now=now)).replayed
    assert asyncio.run(core.database.get(StateAddress(uid, "character", "main"))) == before


def test_retreat_restores_companion_soul(services):
    core = services.core
    uid = "soul-retreat"
    async def run():
        await _create(core, uid)
        for service in (core.character, core.companion):
            plan = await service.plan_battle_settlement(uid, health=40, soul=10, spirit=30)
            operations = plan.operations if service is core.character else (plan.operation,)
            await _commit(core, uid, operations, "damage-" + str(service is core.character))
        started = await core.retreat.start(RetreatStartCommand(uid, "retreat-start", (uid,), seed=7))
        await core.retreat.settle(uid, "retreat-settle", now=started.started_at + timedelta(hours=1))
        for service in (core.character, core.companion):
            spec = await service.combatant(uid)
            assert spec.soul == spec.attributes["神魂上限"]
    asyncio.run(run())


def test_sect_war_soul_result_and_replay(services, monkeypatch):
    core = services.core
    execute = core.combat.execute
    expected = {}
    async def damage(request):
        result = await execute(request)
        def rows(values):
            out = tuple(replace(r, soul=37.0) for r in values)
            expected.update({r.id: r.soul for r in out})
            return out
        left, right = rows(result.left_results), rows(result.right_results)
        return replace(result, left=left[0], right=right[0], left_team=left, right_team=right)
    monkeypatch.setattr(core.combat, "execute", damage)
    async def run():
        for uid in ("soul-war-a", "soul-war-b"):
            await _create(core, uid)
            await core.sect.create(uid, "sect-" + uid, "甲宗" if uid.endswith("a") else "乙宗", (0, 0))
            await core.sect.assemble(uid, "follow-" + uid)
        await core.sect_war.challenge("soul-war-a", "乙宗", "war-challenge")
        started = await core.sect_war.accept_and_start("soul-war-b", "war-accept")
        monkeypatch.setattr(war_module, "_now", lambda: started.ends_at + timedelta(seconds=1))
        await core.sect_war.current("soul-war-a", "war-settle")
        assert len(expected) == 4
        for uid in ("soul-war-a", "soul-war-b"):
            assert dict((await core.character.profile(uid)).resources)["神魂"] == 37
            assert (await core.companion.active_instance(uid)).instance.resources["神魂"] == 37
        before = await core.database.get(StateAddress("soul-war-a", "character", "main"))
        await core.sect_war.view("soul-war-a", started.war_id)
        assert await core.database.get(StateAddress("soul-war-a", "character", "main")) == before
    asyncio.run(run())
