"""判据 宗门-109｜资源生产事务边界

域：宗门 / 灵田灵脉
规则来源：宗主在本宗园区自主操作；最多积存六轮；换地形先结算旧地形成熟轮次。
判什么：封顶和余时、换地形原子结算、完整回放、请求变参、准入与归属竞争、失败回滚、并发去重。
不判什么：不判美术与产量平衡；不使用玩家存档。
覆盖：见 COVERS。
反例：十三轮连收全拿；换地形改写成熟产物；转让后旧宗主仍收；末条失败仍发材料。
"""
import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateMutation, StateAddress, TransactionCommand, LocationMutation
from game.core.location import SpaceChangeCommand
from game.core.sect_production import SectProductionError
from game.features.zongmen_shengchan import SectProductionFeatureError

COVERS = (
    "game/core/sect_production/", "game/features/zongmen_shengchan/",
    "game/cmd/宗门/灵田/", "game/cmd/宗门/灵脉/",
    "game/cmd/宗门/production_common.py", "game/cmd/宗门/production_reply.py",
    "data/玩法/宗门/灵田/", "data/玩法/宗门/灵脉/",
    "data/玩法/宗门/宗门事务/规则/周期.json",
    "data/玩法/宗门/宗门事务/展示/产出通用.json",
)
ALWAYS = False
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
KINDS = ("灵田", "灵脉")


async def _prepare(core, kind):
    suffix = uuid.uuid4().hex[:9]
    users = tuple(f"production-{suffix}-{i}" for i in range(2))
    for i, user in enumerate(users):
        name = "园主" + "".join(chr(0x4e00 + int(c, 16)) for c in suffix) + chr(0x4e20+i)
        await core.character.create(CharacterCreateCommand(user, "create", name, "男", (60, 30), ""))
    leader, other = users
    sect = await core.sect.create(leader, "sect", "园宗"+suffix, (60, 30))
    await core.sect.invite(leader, other, "invite")
    await core.sect.accept(other, "accept")
    for user in users:
        await core.location.change_space(SpaceChangeCommand(user, "enter", (user,), "芥子空间", sect.space_id))
    result = await core.sect_production.collect(kind, leader, "start", now=T0, start=True)
    return leader, other, sect, result.view.facility.period_seconds


async def _facts(core, users, sect):
    return (tuple([await core.database.list_for_user(u) for u in users]),
            await core.database.get_shared_entity("宗门灵田", sect.sect_id),
            await core.database.get_shared_entity("宗门灵脉", sect.sect_id))


async def _op(core, user, request, operations):
    return await core.database.commit(TransactionCommand(user, request, "判据准备", tuple(operations), {}))


@pytest.mark.parametrize("kind", KINDS)
def test_storage_cap_preserves_fraction_and_empty_receipt(services, kind):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        now = T0 + timedelta(seconds=period*13+123)
        first = await core.sect_production.collect(kind, user, "harvest", now=now)
        assert first.settled_cycles == 6 and first.view.pending_cycles == 0
        assert first.view.last_settled_at == T0 + timedelta(seconds=period*13)
        assert first.view.next_cycle_seconds == period-123
        second = await core.sect_production.collect(kind, user, "empty", now=now)
        assert second.settled_cycles == 0 and not second.outputs and second.spirit_stones == 0
        assert second.spirit_stones_after == first.spirit_stones_after
        saved = await _facts(core, (user, other), sect)
        replay = await core.sect_production.collect(kind, user, "empty", now=now+timedelta(seconds=period))
        assert replay == replace(second, replayed=True)
        assert await _facts(core, (user, other), sect) == saved
        next_result = await core.sect_production.collect(kind, user, "next", now=now+timedelta(seconds=period-123))
        assert next_result.settled_cycles == 1
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("clear", (False, True))
def test_terrain_settles_old_pool_and_preserves_fraction(services, kind, clear):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        p = core.sect_production
        prefix = "灵植" if kind == "灵田" else "灵矿"
        old, new = prefix+"-草甸", prefix+"-竹林"
        await p.select_terrain(kind, user, "first-terrain", old, now=T0)
        mature = T0+timedelta(seconds=period*9+77)
        result = (await p.clear_terrain(kind, user, "switch", now=mature) if clear else
                  await p.select_terrain(kind, user, "switch", new, now=mature))
        expected, stones = p._roll(result.view.facility, sect.sect_id, 3, 6, 1.0, old)
        assert result.outputs == expected and result.spirit_stones == stones
        assert result.settled_cycles == 6
        assert result.view.terrain == ("" if clear else new)
        assert result.view.next_cycle_seconds == period-77 and result.view.pending_cycles == 0
        assert all(o.content_id in core.data.pool_members((old,), "基础物品") for o in result.outputs)
        saved = await _facts(core, (user, other), sect)
        replay = (await p.clear_terrain(kind, user, "switch", now=mature+timedelta(seconds=period)) if clear else
                  await p.select_terrain(kind, user, "switch", new, now=mature+timedelta(seconds=period)))
        assert replay == replace(result, replayed=True)
        assert await _facts(core, (user, other), sect) == saved
        next_result = await p.collect(kind, user, "next", now=mature+timedelta(seconds=period-77))
        expected, stones = p._roll(result.view.facility, sect.sect_id, 9, 1, 1.0, "" if clear else new)
        assert next_result.outputs == expected and next_result.spirit_stones == stones
        from game.cmd.宗门.production_reply import placed
        document = placed(services.features.zongmen_shengchan.copy(), result, ())
        assert document is not None
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_original_result_survives_transfer_and_departure(services, kind):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        p = core.sect_production
        result = await p.collect(kind, user, "harvest", now=T0+timedelta(seconds=period))
        await core.sect.transfer(user, other, "transfer")
        await core.sect.leave(user, "leave")
        saved = await _facts(core, (user, other), sect)
        replay = await p.collect(kind, user, "harvest")
        assert replay == replace(result, replayed=True)
        start = await services.features.zongmen_shengchan.start(kind, user, "start")
        assert start.replayed and start.newly_started
        assert await _facts(core, (user, other), sect) == saved
        with pytest.raises(SectProductionError):
            await p.collect(kind, user, "new")
        current = await p.collect(kind, other, "new-owner", now=T0+timedelta(seconds=period*2))
        assert current.settled_cycles == 1
        assert await core.asset.spirit_stone_balance(other) == current.spirit_stones_after
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("mutation", ("other-kind", "clear", "other-terrain", "start"))
def test_request_changes_rejected(services, kind, mutation):
    async def run():
        core = services.core
        user, other, sect, _ = await _prepare(core, kind)
        p = core.sect_production
        terrain = ("灵植" if kind == "灵田" else "灵矿")+"-草甸"
        await p.select_terrain(kind, user, "same", terrain, now=T0)
        saved = await _facts(core, (user, other), sect)
        with pytest.raises(SectProductionError):
            if mutation == "other-kind":
                await p.collect("灵脉" if kind == "灵田" else "灵田", user, "same")
            elif mutation == "clear":
                await p.clear_terrain(kind, user, "same")
            elif mutation == "other-terrain":
                await p.select_terrain(kind, user, "same", terrain.replace("草甸", "竹林"))
            else:
                await p.collect(kind, user, "same", start=True)
        assert await _facts(core, (user, other), sect) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("action", ("collect", "terrain", "clear"))
def test_rollback_and_concurrent_identical_request(services, monkeypatch, kind, action):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        p = core.sect_production
        async def perform():
            now = T0+timedelta(seconds=period*2+31)
            if action == "terrain":
                return await p.select_terrain(kind, user, "work", ("灵植" if kind == "灵田" else "灵矿")+"-草甸", now=now)
            if action == "clear":
                return await p.clear_terrain(kind, user, "work", now=now)
            return await p.collect(kind, user, "work", now=now)
        saved = await _facts(core, (user, other), sect)
        commit = core.database.commit
        async def fail(command):
            if command.business_type == "宗门资源生产":
                command = replace(command, operations=(*command.operations, StateMutation(user,"production_probe","missing",{},999)))
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", fail)
            with pytest.raises(SectProductionError):
                await perform()
        assert await _facts(core, (user, other), sect) == saved
        assert await core.database.committed_transaction(user, "work") is None
        count = 0
        ready = asyncio.Event()
        async def synchronized(command):
            nonlocal count
            if command.business_type == "宗门资源生产":
                count += 1
                if count == 2: ready.set()
                await asyncio.wait_for(ready.wait(), 10)
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", synchronized)
            results = await asyncio.gather(perform(), perform())
        assert {r.replayed for r in results} == {True, False}
        assert replace(results[0], replayed=False) == replace(results[1], replayed=False)
        assert results[0].settled_cycles == 2
        for output in results[0].outputs:
            stacks = await core.asset.inventory_stacks(user, output.content_id)
            assert sum(row.quantity for row in stacks if row.grade.grade_id == output.grade_id) == output.quantity
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("race", ("transfer", "dissolve", "member-leave", "contribution", "location", "hosting"))
def test_commit_rechecks_ownership_location_admission_and_multiplier(services, monkeypatch, kind, race):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        p = core.sect_production
        commit = core.database.commit
        after_race = None
        async def interleave(command):
            nonlocal after_race
            if command.business_type == "宗门资源生产":
                if race == "transfer":
                    await core.sect.transfer(user, other, "transfer")
                elif race == "dissolve":
                    await core.sect.disband(user, "dissolve")
                elif race == "member-leave":
                    await core.sect.leave(other, "leave")
                elif race == "contribution":
                    plan = await core.character.plan_contribution_change(other, delta=100000)
                    await _op(core, other, "contribution", (plan.operation,))
                elif race == "location":
                    loc = await core.location.current(user)
                    await _op(core, user, "move", (LocationMutation(user, (60,30), loc.version),))
                else:
                    await core.hosting.start(user, "hosting", ("闭关",), now=datetime.now(timezone.utc))
                after_race = await _facts(core, (user, other), sect)
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", interleave)
            with pytest.raises(SectProductionError):
                await p.collect(kind, user, "harvest", now=T0+timedelta(seconds=period))
        assert await _facts(core, (user, other), sect) == after_race
        assert await core.database.committed_transaction(user, "harvest") is None
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_elder_and_busy_leader_cannot_use_facility(services, kind):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        await core.sect.appoint_elder(user, other, "elder")
        p = core.sect_production
        for action in (lambda: p.view(kind, other), lambda: p.collect(kind, other, "deny"),
                       lambda: p.clear_terrain(kind, other, "deny")):
            with pytest.raises(SectProductionError): await action()
        await core.hosting.start(user, "hosting", ("闭关",), now=datetime.now(timezone.utc))
        saved = await _facts(core, (user, other), sect)
        with pytest.raises(SectProductionError): await p.view(kind, user)
        with pytest.raises(SectProductionError): await p.collect(kind, user, "deny")
        assert await _facts(core, (user, other), sect) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_concurrent_initialization_replays_one_start(services, monkeypatch, kind):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        # 清理的是本判据刚创建的测试设施，随后验证真实开启路径。
        record = await core.database.get_shared_entity("宗门"+kind, sect.sect_id)
        from game.core.database import SharedEntityMutation
        await _op(core, user, "reset-probe", (SharedEntityMutation("宗门"+kind, sect.sect_id, None, record.version),))
        commit = core.database.commit
        count, ready = 0, asyncio.Event()
        async def synchronized(command):
            nonlocal count
            if command.business_type == "宗门资源生产":
                count += 1
                if count == 2: ready.set()
                await asyncio.wait_for(ready.wait(), 10)
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", synchronized)
            results = await asyncio.gather(
                services.features.zongmen_shengchan.start(kind, user, "new-start"),
                services.features.zongmen_shengchan.start(kind, user, "new-start"),
            )
        assert {row.replayed for row in results} == {False, True}
        assert all(row.newly_started and row.settled_cycles == 0 for row in results)
        assert replace(results[0], replayed=False) == replace(results[1], replayed=False)
        with pytest.raises(SectProductionFeatureError):
            await services.features.zongmen_shengchan.collect(kind, user, "new-start")
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_distinct_requests_cannot_collect_same_cycles(services, monkeypatch, kind):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        commit = core.database.commit
        count, ready = 0, asyncio.Event()
        async def synchronized(command):
            nonlocal count
            if command.business_type == "宗门资源生产":
                count += 1
                if count == 2: ready.set()
                await asyncio.wait_for(ready.wait(), 10)
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", synchronized)
            results = await asyncio.gather(*(
                core.sect_production.collect(kind, user, request, now=T0+timedelta(seconds=period))
                for request in ("a", "b")
            ), return_exceptions=True)
        successes = [row for row in results if not isinstance(row, Exception)]
        failures = [row for row in results if isinstance(row, Exception)]
        assert len(successes) == 1 and len(failures) == 1
        assert isinstance(failures[0], SectProductionError)
        assert successes[0].settled_cycles == 1
        for output in successes[0].outputs:
            stacks = await core.asset.inventory_stacks(user, output.content_id)
            assert sum(row.quantity for row in stacks if row.grade.grade_id == output.grade_id) == output.quantity
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_missing_current_state_field_fails_without_default(services, kind):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        from game.core.database import SharedEntityMutation
        record = await core.database.get_shared_entity("宗门"+kind, sect.sect_id)
        value = dict(record.value)
        value.pop("选定地形")
        await _op(core, user, "incomplete", (SharedEntityMutation("宗门"+kind, sect.sect_id, value, record.version),))
        saved = await _facts(core, (user, other), sect)
        with pytest.raises(SectProductionError):
            await core.sect_production.collect(kind, user, "harvest", now=T0+timedelta(seconds=period))
        with pytest.raises(SectProductionError):
            await core.sect_production.view(kind, user)
        assert await _facts(core, (user, other), sect) == saved
    asyncio.run(run())


def test_real_terrain_endpoint_uses_shared_template(services, monkeypatch):
    async def run():
        import json
        from game.cmd.宗门.灵田 import site
        core = services.core
        user, other, sect, period = await _prepare(core, "灵田")
        await services.features.wangye.set_public(user, "public", True)
        monkeypatch.setattr(site, "current_game_services", lambda: services)
        response = await site.lingtian_data("user:"+user)
        value = json.loads(response.body)
        assert response.status_code == 200 and value["notice"] == ""
        assert value["started"] is True and len(value["terrains"]) > 0
        assert "{资源}" not in value["terrain_hint"] and "灵植" in value["terrain_hint"]
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_command_guard_allows_replay_while_new_action_remains_frozen(services, monkeypatch, kind):
    async def run():
        import importlib
        from types import SimpleNamespace
        from game.cmd import access_guard
        from game.cmd.宗门 import production_common
        from game.cmd import command as command_registry
        importlib.import_module("game.cmd.宗门."+kind)
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        await core.hosting.start(user, "hosting", ("闭关",), now=datetime.now(timezone.utc))
        rule = next(row[3] for row in command_registry._registered_command_routes if row[0] == kind)
        monkeypatch.setattr(access_guard, "current_game_services", lambda: services)
        monkeypatch.setattr(production_common, "current_game_services", lambda: services)
        messages = []
        async def send(document): messages.append(document)
        monkeypatch.setattr(production_common, "send_game_reply", send)
        context = SimpleNamespace(command_metadata={"guard_rule": rule},
                                  message_context=SimpleNamespace(game_user_id=user, request_id="start"))
        decision = await access_guard.game_access_guard(context)
        assert not decision.blocked
        saved = await _facts(core, (user, other), sect)
        await production_common.dispatch(kind, user, "开启", "start", None)
        assert len(messages) == 1
        await production_common.dispatch(kind, user, "收取", "new", None)
        assert len(messages) == 2
        assert await _facts(core, (user, other), sect) == saved
        assert await core.database.committed_transaction(user, "new") is None
    asyncio.run(run())
