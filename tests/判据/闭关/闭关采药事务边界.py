"""判据 闭关-104｜闭关采药事务边界

域：闭关 / 采药 / 会话交割
规则来源：六轮预计算、完整轮次结算、领队统一结束，奖励和行为释放同事务。
判什么：真实开始与结算、分段交付、多人归属、请求重放变参、并发去重、末条SQL失败回滚及重试。
不判什么：不重做感悟概率、三资源恢复数值或采集平衡。
覆盖：见 COVERS。
反例：开新轮后旧请求领取新轮奖励；成员借领队请求回放；旧会话释放另一个活动。
"""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.companion.service import _instance_value
from game.core.database import StateAddress, StateMutation, TransactionCommand
from game.core.gathering import GatheringError, GatheringStartCommand
from game.core.player_state import StateContextUpdateCommand
from game.core.retreat import RetreatError, RetreatStartCommand
from game.core.world import LocationQuery

COVERS = ("game/core/retreat/", "game/core/gathering/", "game/features/biguan/", "game/features/caiyao/")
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


async def _progress(core, kind, owner, now):
    if kind == "闭关":
        return await core.retreat.progress(owner, now=now)
    return await core.gathering.progress(kind, owner, now=now)


async def _states(core, users):
    return tuple([await core.database.list_for_user(owner) for owner in users])


def _business(kind, phase):
    return kind + ("开始" if phase == "start" else "出关" if kind == "闭关" else "结束")


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("seconds,rounds", [(0, 0), (299, 0), (300, 1), (899, 2), (1800, 6), (3600, 6)])
def test_round_boundaries_deliver_only_unlocked_results(services, kind, seconds, rounds):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        started = await _start(core, kind, _command(kind, users))
        assert started.participant_count == 2 and started.companion_count == 1
        saved = await _states(core, users)
        now = START + timedelta(seconds=seconds)
        progresses = [await _progress(core, kind, owner, now) for owner in users]
        assert await _states(core, users) == saved
        assert all(row.completed_rounds == rounds for row in progresses)
        before = {}
        if kind == "采药":
            for owner, progress in zip(users, progresses, strict=True):
                for item in progress.own_items:
                    before[owner, item.item_id, item.grade_id] = sum(
                        row.quantity for row in await core.asset.inventory_stacks(owner, item.item_id)
                        if row.grade.grade_id == item.grade_id)
        result = await _settle(core, kind, users[0], now=now)
        assert result.completed_rounds == rounds
        assert tuple(row.game_user_id for row in result.users) == users
        for owner, progress, summary in zip(users, progresses, result.users, strict=True):
            assert (await core.player_state.current(owner)).states["行为"].name == "空闲"
            if kind == "采药":
                assert summary.items == progress.own_items
                for item in summary.items:
                    current = sum(row.quantity for row in await core.asset.inventory_stacks(owner, item.item_id)
                                  if row.grade.grade_id == item.grade_id)
                    assert current - before[owner, item.item_id, item.grade_id] == item.quantity
            else:
                assert [(row.round_number, row.content_id, row.grade_id, row.category) for row in summary.insights] == [
                    (row.round_number, row.content_id, row.grade_id, row.category) for row in progress.own_insights]
                assert all(row.experience_gained == 0 for row in summary.characters) if rounds == 0 else all(row.experience_gained > 0 for row in summary.characters)
                received = {}
                for insight in summary.insights:
                    key = insight.category, insight.content_id
                    if key not in received or core.asset.grade(insight.grade_id).order > core.asset.grade(received[key]).order:
                        received[key] = insight.grade_id
                for (category, content), grade in received.items():
                    assert (await core.asset.cultivation_ownership(owner, category, content, grade)).grade.grade_id == grade
                resources = dict((await core.character.profile(owner)).resources)
                assert (summary.characters[0].health, summary.characters[0].spirit, summary.characters[0].soul) == (
                    resources["血气"], resources["精神"], resources["神魂"])
        if kind == "采药":
            assert result.total_quantity == sum(item.quantity for row in result.users for item in row.items)
        saved = await _states(core, users)
        replay = await _settle(core, kind, users[0], now=now + timedelta(hours=1))
        assert replace(replay, replayed=False) == result
        assert await _states(core, users) == saved
        with pytest.raises(ERRORS):
            await _settle(core, kind, users[0], "different-request", now=now)
        assert await _states(core, users) == saved
    asyncio.run(run())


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


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("field", ["participants", "seed", "started_at"])
def test_start_replay_rejects_changed_parameters(services, kind, field):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        command = _command(kind, users)
        await _start(core, kind, command)
        changed = (replace(command, participant_user_ids=(users[0],)) if field == "participants" else
                   replace(command, seed=8) if field == "seed" else replace(command, started_at=START + timedelta(seconds=1)))
        saved = await _states(core, users)
        with pytest.raises(ERRORS):
            await _start(core, kind, changed)
        assert await _states(core, users) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_old_requests_replay_original_session_after_new_start(services, kind):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        command = _command(kind, users)
        first = await _start(core, kind, command)
        settled = await _settle(core, kind, users[0])
        second = await _start(core, kind, _command(kind, users, "second", started_at=START + timedelta(hours=2)))
        saved = await _states(core, users)
        replay = await _start(core, kind, command)
        assert replace(replay, replayed=False) == first
        replay = await _settle(core, kind, users[0])
        assert replace(replay, replayed=False) == settled
        assert await _states(core, users) == saved
        assert (await _progress(core, kind, users[0], START + timedelta(hours=2))).session_id == second.session_id
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("settled", [False, True])
def test_member_cannot_end_or_replay_leader_settlement(services, kind, settled):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        await _start(core, kind, _command(kind, users))
        if settled:
            await _settle(core, kind, users[0])
        saved = await _states(core, users)
        with pytest.raises(ERRORS):
            await _settle(core, kind, users[1])
        assert await _states(core, users) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("phase", ["start", "settle"])
@pytest.mark.parametrize("same_request", [False, True])
def test_overlapping_requests_never_deliver_twice(services, monkeypatch, kind, phase, same_request):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        command = _command(kind, users)
        if phase == "settle":
            await _start(core, kind, command)
        original = core.database.commit
        gate = asyncio.Event()
        calls = 0
        async def overlapping(command):
            nonlocal calls
            if command.business_type == _business(kind, phase):
                calls += 1
                if calls == 2:
                    gate.set()
                await gate.wait()
            return await original(command)
        monkeypatch.setattr(core.database, "commit", overlapping)
        async def perform(index):
            request = phase if same_request or index == 0 else phase + "-other"
            if phase == "start":
                return await _start(core, kind, replace(command, request_id=request))
            return await _settle(core, kind, users[0], request)
        results = await asyncio.wait_for(asyncio.gather(perform(0), perform(1), return_exceptions=True), 15)
        assert all(not isinstance(row, Exception) or isinstance(row, ERRORS) for row in results), results
        successful = [(index, row) for index, row in enumerate(results) if not isinstance(row, Exception)]
        assert sum(not row.replayed for _, row in successful) == 1, results
        saved = await _states(core, users)
        index, result = successful[0]
        replay = await perform(index)
        assert replay.replayed and replace(replay, replayed=False) == replace(result, replayed=False)
        assert await _states(core, users) == saved
        if phase == "settle":
            for owner in users:
                assert (await core.player_state.current(owner)).states["行为"].name == "空闲"
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_last_member_busy_does_not_leave_partial_start(services, kind):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        await _start(core, kind, _command(kind, (users[1],), "member-busy"))
        saved = await _states(core, users)
        with pytest.raises(ERRORS):
            await _start(core, kind, _command(kind, users))
        assert await _states(core, users) == saved
        assert await core.database.committed_transaction(users[0], "start") is None
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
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


@pytest.mark.parametrize("kind", KINDS)
def test_feature_replay_bypasses_current_group_and_travel(services, monkeypatch, kind):
    async def run():
        core = services.core
        users = await _prepare(services, kind, count=1)
        feature = services.features.biguan if kind == "闭关" else services.features.caiyao
        first = await feature.start(users[0], "feature-start")
        await _settle(core, kind, users[0], now=first.maximum_ends_at)
        await feature.start(users[0], "feature-second")
        saved = await _states(core, users)
        async def forbidden(*args, **kwargs):
            raise AssertionError("旧请求不得重新寻路或解析当前同行")
        monkeypatch.setattr(core.action_group, "participants", forbidden)
        if kind == "闭关":
            monkeypatch.setattr(core.auto_travel, "ensure_at_function", forbidden)
        replay = await feature.start(users[0], "feature-start")
        assert replace(replay, replayed=False) == first
        assert await _states(core, users) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("phase", ["start", "settle"])
def test_request_used_by_another_business_is_domain_conflict(services, kind, phase):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        if phase == "settle":
            await _start(core, kind, _command(kind, users))
        grant = await core.asset.plan_spirit_stone_change(users[0], 1)
        await _commit(core, users[0], phase, grant.operations)
        saved = await _states(core, users)
        with pytest.raises(ERRORS):
            if phase == "start":
                await _start(core, kind, _command(kind, users))
            else:
                await _settle(core, kind, users[0])
        assert await _states(core, users) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_behavior_change_between_validation_and_release_rolls_back(services, monkeypatch, kind):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        started = await _start(core, kind, _command(kind, users))
        changed = False
        after_change = None
        async def reassign():
            nonlocal changed, after_change
            if changed:
                return
            changed = True
            snapshot = await core.player_state.current(users[1])
            behavior = snapshot.states["行为"]
            context = dict(behavior.context)
            context["闭关编号" if kind == "闭关" else "采集编号"] = "another-session"
            plan = await core.player_state.plan_context_update(
                StateContextUpdateCommand(users[1], "行为", context, behavior.state_id))
            await _commit(core, users[1], "reassign", (plan.mutation,))
            after_change = await _states(core, users)
        if kind == "闭关":
            original = core.character.plan_retreat_settlement
            async def interleaved(owner, **kwargs):
                result = await original(owner, **kwargs)
                if owner == users[1]:
                    await reassign()
                return result
            monkeypatch.setattr(core.character, "plan_retreat_settlement", interleaved)
        else:
            original = core.asset.plan_inventory_changes
            async def interleaved(owner, changes):
                result = await original(owner, changes)
                if owner == users[1]:
                    await reassign()
                return result
            monkeypatch.setattr(core.asset, "plan_inventory_changes", interleaved)
        with pytest.raises(ERRORS):
            await _settle(core, kind, users[0])
        assert changed and await _states(core, users) == after_change
        assert await core.database.committed_transaction(users[0], "settle") is None
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_rebuilt_services_recover_without_rerolling(services, monkeypatch, kind):
    async def run():
        from game.app import build_game_services
        core = services.core
        users = await _prepare(services, kind)
        started = await _start(core, kind, _command(kind, users))
        now = START + timedelta(seconds=899)
        original = await _progress(core, kind, users[0], now)
        saved = await _states(core, users)
        rebuilt = build_game_services()
        try:
            service = rebuilt.core.retreat if kind == "闭关" else rebuilt.core.gathering
            def forbidden(*args, **kwargs):
                raise AssertionError("恢复会话不应重新生成随机结果")
            monkeypatch.setattr(service, "_precompute_insights" if kind == "闭关" else "_precompute_items", forbidden)
            assert await _progress(rebuilt.core, kind, users[0], now) == original
            assert replace(await _start(rebuilt.core, kind, _command(kind, users)), replayed=False) == started
            assert await _states(rebuilt.core, users) == saved
            result = await _settle(rebuilt.core, kind, users[0], now=now)
            assert result.completed_rounds == 2
        finally:
            rebuilt.core.database.close()
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("phase", ["start", "settle"])
def test_real_clock_overlap_returns_only_domain_conflicts(services, monkeypatch, kind, phase):
    async def run():
        core = services.core
        users = await _prepare(services, kind, count=1)
        command = _command(kind, users, seed=None, started_at=None)
        if phase == "settle":
            await _start(core, kind, command)
        commit = core.database.commit
        gate = asyncio.Event()
        count = 0
        async def overlapping(command):
            nonlocal count
            if command.business_type == _business(kind, phase):
                count += 1
                if count == 2:
                    gate.set()
                await gate.wait()
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", overlapping)
        async def perform():
            if phase == "start":
                return await _start(core, kind, command)
            if kind == "闭关":
                return await core.retreat.settle(users[0], "settle")
            return await core.gathering.settle(kind, users[0], "settle")
        results = await asyncio.wait_for(asyncio.gather(perform(), perform(), return_exceptions=True), 15)
        assert all(not isinstance(row, Exception) or isinstance(row, ERRORS) for row in results), results
        assert sum(not isinstance(row, Exception) and not row.replayed for row in results) == 1
        saved = await _states(core, users)
        assert (await perform()).replayed
        assert await _states(core, users) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_legacy_start_without_log_or_companion_count_replays(services, monkeypatch, kind):
    async def run():
        core = services.core
        users = await _prepare(services, kind)
        command = _command(kind, users)
        started = await _start(core, kind, command)
        category = "retreat_session" if kind == "闭关" else "gathering_session"
        snapshot = await core.database.get(StateAddress(users[0], category, started.session_id))
        value = dict(snapshot.value)
        value.pop("同行道侣数")
        await _commit(core, users[0], "legacy", (StateMutation(users[0], category, started.session_id, value, snapshot.version),))
        await _settle(core, kind, users[0])
        await _start(core, kind, _command(kind, users, "next"))
        original = core.database.committed_transaction
        async def without_start_log(owner, request):
            return None if request == "start" else await original(owner, request)
        monkeypatch.setattr(core.database, "committed_transaction", without_start_log)
        saved = await _states(core, users)
        replay = await _start(core, kind, command)
        assert replace(replay, replayed=False) == started
        assert await _states(core, users) == saved
    asyncio.run(run())
