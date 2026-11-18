"""判据 闭关-104｜闭关采药事务边界

域：闭关
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


from dataclasses import replace


from datetime import datetime, timedelta, timezone


import uuid


import pytest


from game.core.character.contracts import CharacterCreateCommand


from game.core.companion.service import _instance_value


from game.core.database import StateMutation, TransactionCommand


from game.core.gathering import GatheringError, GatheringStartCommand


from game.core.retreat import RetreatError, RetreatStartCommand


from game.core.world import LocationQuery


COVERS = ('game/core/retreat/', 'game/core/gathering/', 'game/core/asset/', 'game/core/database/', 'game/features/maintenance/')


ALWAYS = False


KINDS = ("闭关", "采药")


ERRORS = (RetreatError, GatheringError)


START = datetime(2026, 11, 18, tzinfo=timezone.utc)


async def _commit(core, owner, request, operations):
    return await core.database.commit(TransactionCommand(owner, request, "判据准备", tuple(operations), {}))


async def _prepare(services, kind, count=2, companion=True):
    core = services.core
    xy = (15, 17)
    if kind == "采药" and not core.world.locate(LocationQuery(xy=xy)).plant_pool:
        xy = next((x, y) for x in range(100) for y in range(100)
                  if core.world.locate(LocationQuery(xy=(x, y))).plant_pool)
    suffix = uuid.uuid4().hex[:8]
    users = []
    for index in range(count):
        owner = f"activity-{suffix}-{index}"
        name = "活动" + "".join(chr(ord("甲") + int(c, 16)) for c in suffix) + chr(ord("甲") + index)
        await core.character.create(CharacterCreateCommand(owner, "create", name, "男", xy, ""))
        users.append(owner)
    if companion:
        definition = core.companion.definition("500001")
        instance = core.companion._new_instance(definition, None)
        await _commit(core, users[0], "companion", (
            StateMutation(users[0], "companion_instance", "500001", _instance_value(instance, core.forging), 0),
            StateMutation(users[0], "companion_active", "main", {"道侣编号": "500001"}, 0),
            StateMutation(users[0], "companion_relation", "500001", {"当前好感": 100,
                "首次邀约时间": "2026-11-18T00:00:00+00:00", "赠礼累计": {}}, 0)))
    return tuple(users)


def _command(kind, users, request="start", seed=7, started_at=START):
    if kind == "闭关":
        return RetreatStartCommand(users[0], request, users, seed, started_at)
    return GatheringStartCommand(kind, users[0], request, users, seed, started_at)


async def _start(core, kind, command):
    return await (core.retreat if kind == "闭关" else core.gathering).start(command)


async def _settle(core, kind, owner, request="settle", now=None):
    if kind == "闭关":
        return await core.retreat.settle(owner, request, now=now or START + timedelta(hours=1))
    return await core.gathering.settle(kind, owner, request, now=now or START + timedelta(hours=1))


async def _states(core, users):
    return tuple([await core.database.list_for_user(owner) for owner in users])


def _business(kind, phase):
    return kind + ("开始" if phase == "start" else "出关" if kind == "闭关" else "结束")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("phase", ["start", "settle"])
def test_final_sql_failure_rolls_back_whole_group_and_retries(services, monkeypatch, kind, phase):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        command = _command(kind, users)
        if phase == "settle":
            await _start(core, kind, command)
        saved = await _states(core, users)
        commit = core.database.commit
        count = 0
        async def fail_last(command):
            nonlocal count
            if command.business_type == _business(kind, phase):
                count += 1
                if count == 1:
                    command = replace(command, operations=(*command.operations,
                        StateMutation(users[0], "activity_probe", "missing", {}, 999)))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail_last)
        async def perform():
            return await _start(core, kind, command) if phase == "start" else await _settle(core, kind, users[0])
        with pytest.raises(ERRORS):
            await perform()
        assert count == 1 and await _states(core, users) == saved
        assert await core.database.committed_transaction(users[0], phase) is None
        result = await perform()
        assert not result.replayed and count == 2
        saved = await _states(core, users)
        assert (await perform()).replayed
        assert await _states(core, users) == saved and count == 2
    asyncio.run(run())


@pytest.mark.parametrize("kind", ('闭关',))
def test_old_group_never_releases_members_new_session(services, kind):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        await _start(core, kind, _command(kind, users))
        release = await core.player_state.plan_finish_behavior(users[1])
        await _commit(core, users[1], "leave-old", (release.mutation,))
        await _start(core, kind, _command(kind, (users[1],), "member-new"))
        saved = await _states(core, users)
        with pytest.raises(ERRORS):
            await _settle(core, kind, users[0])
        assert await _states(core, users) == saved
        assert await core.database.committed_transaction(users[0], "settle") is None
    asyncio.run(run())


def test_cleanup_preserves_latest_running_and_replay_references_atomically(services, monkeypatch):
    from game.core.character import CharacterCreateCommand
    async def run():
        core = services.core
        await core.character.create(CharacterCreateCommand("cleanup", "create", "清理边界", "男", (60,30), ""))
        records = tuple(StateMutation("cleanup", "gathering_session", str(i), {"完成": True}, 0)
                        for i in range(201))
        await core.database.commit(TransactionCommand("cleanup", "history", "判据准备", records,
            {"采集编号": "1"}))
        await core.database.commit(TransactionCommand("cleanup", "latest", "判据准备",
            (StateMutation("cleanup", "gathering_latest", "采药",
                {"发起者": "cleanup", "采集编号": "2"}, 0),), {}))
        commit = core.database.commit
        async def race(command):
            if command.business_type == "历史数据清理":
                await commit(TransactionCommand("cleanup", "pointer-race", "判据准备",
                    (StateMutation("cleanup", "gathering_latest", "采矿",
                        {"发起者": "cleanup", "采集编号": "3"}, 0),), {}))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", race)
        assert await services.features.maintenance._prune_activity() == 0
        assert len(await core.database.list_for_user("cleanup", state_type="gathering_session")) == 201
        monkeypatch.setattr(core.database, "commit", commit)
        assert await services.features.maintenance._prune_activity() == 198
        assert {v.address.state_key for v in await core.database.list_for_user("cleanup", state_type="gathering_session")} == {"1", "2", "3"}
    asyncio.run(run())
