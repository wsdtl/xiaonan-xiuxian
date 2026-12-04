"""判据 闭关-104｜闭关采药事务边界

域：闭关
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重、归属及托管采集的完整单位。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


from dataclasses import replace


from datetime import datetime, timedelta, timezone


import uuid


import pytest


from plugins.xiuxian.game import app
from plugins.xiuxian.game.cmd.access_guard import register_game_access_guard, unregister_game_access_guard
from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.companion.service import _instance_value


from plugins.xiuxian.game.core.database import StateAddress, StateMutation, TransactionCommand


from plugins.xiuxian.game.core.gathering import GatheringConflictError, GatheringError, GatheringStartCommand
from plugins.xiuxian.game.core.gathering import service as gathering_service
from plugins.xiuxian.game.core.gathering.plan import completed_units, plan_drop_hits, scaled_quantity
from plugins.xiuxian.game.core.time_units import elapsed_units
from plugins.xiuxian.game.core.location import LocationMoveCommand


from plugins.xiuxian.game.core.retreat import RetreatError, RetreatStartCommand


from plugins.xiuxian.game.core.world import LocationQuery
from launch.adapter import dispatch_local_message


from random import Random


def test_gathering_completed_units_is_bounded() -> None:
    assert elapsed_units(299, 300) == 0
    assert elapsed_units(300, 300) == 1
    assert completed_units(0, 300, 10) == 0
    assert completed_units(299, 300, 10) == 0
    assert completed_units(300, 300, 10) == 1
    assert completed_units(3_100, 300, 10) == 10
    assert completed_units(-5, 300, 10) == 0


def test_gathering_quantity_scaling_is_seeded() -> None:
    assert scaled_quantity(10, 1.0, Random(1)) == 10
    assert scaled_quantity(10, 1.5, Random(1)) == 15
    assert scaled_quantity(10, 1.25, Random(1)) == 13
    assert scaled_quantity(10, 1.25, Random(2)) == 12


def test_gathering_drop_plan_is_pure_and_seeded() -> None:
    missed = plan_drop_hits(
        source=Random(1), drop_percent=0, pity_batches=5,
        unit_limit=1, use_pity=True, misses=0,
    )
    assert missed.unit_hits == (False,)
    assert missed.next_misses == 1 and not missed.triggered
    forced = plan_drop_hits(
        source=Random(1), drop_percent=0, pity_batches=5,
        unit_limit=1, use_pity=True, misses=5,
    )
    assert forced.unit_hits == (True,)
    assert forced.next_misses == 0 and forced.triggered
    hosted = plan_drop_hits(
        source=Random(7), drop_percent=100, pity_batches=5,
        unit_limit=3, use_pity=False, misses=4,
    )
    assert hosted.unit_hits == (True, True, True)
    assert hosted.next_misses == 4 and not hosted.triggered


COVERS = ('plugins/xiuxian/game/core/retreat/', 'plugins/xiuxian/game/core/gathering/', 'plugins/xiuxian/game/core/asset/', 'plugins/xiuxian/game/core/database/', 'plugins/xiuxian/game/features/maintenance/', 'plugins/xiuxian/game/features/biguan/', 'plugins/xiuxian/game/cmd/行动/闭关/', 'plugins/xiuxian/game/cmd/行动/gathering.py', 'plugins/xiuxian/game/features/caiyao/service.py',
    "plugins/xiuxian/game/cmd/行动/gathering_reply.py",
    "plugins/xiuxian/game/features/_gathering/",
    "plugins/xiuxian/game/features/activity_recovery.py",
    "plugins/xiuxian/templates/采集-结束.md",
)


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


@pytest.mark.parametrize(
    ("kind", "elapsed", "with_companion", "expected_units"),
    [("采药", 1, False, 0), ("采矿", 600, True, 2)],
)
def test_hosted_gathering_settles_completed_labor_units(
    services, monkeypatch, kind, elapsed, with_companion, expected_units,
):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    clock = START
    real_utc = gathering_service.utc

    def frozen_utc(value, **kwargs):
        return real_utc(clock if value is None else value, **kwargs)

    monkeypatch.setattr(gathering_service, "utc", frozen_utc)
    modes = services.core.gathering._modes
    monkeypatch.setitem(modes, kind, replace(modes[kind], drop_percent=100))
    register_game_access_guard()
    try:
        async def run():
            nonlocal clock
            core = services.core
            (user,) = await _prepare(services, kind, count=1, companion=with_companion)
            plan = await core.hosting.start(user, "host-start", (kind,) * 2, now=START)
            begin = await core.hosting.claim_execution(plan.session_id, now=START)
            assert begin is not None and begin.units == 2
            result = await dispatch_local_message(
                game_user_id=user, raw_message=begin.command, event_id=begin.request_id,
            )
            assert result.matched and await core.hosting.verify_execution(begin)
            await core.hosting.complete_execution(begin, success=True, now=START)

            clock = START + timedelta(seconds=elapsed)
            if expected_units:
                ending = await core.hosting.claim_execution(plan.session_id, now=clock)
                assert ending is not None
                result = await dispatch_local_message(
                    game_user_id=user, raw_message=ending.command, event_id=ending.request_id,
                )
                assert await core.hosting.verify_execution(ending)
            else:
                result = await dispatch_local_message(
                    game_user_id=user, raw_message="取消托管", event_id="host-cancel",
                )
                assert await core.hosting.current(user) is None
            assert result.matched

            started = await core.gathering.committed_start(kind, user, begin.request_id)
            assert started.maximum_ends_at == START + timedelta(minutes=10)
            record = await core.database.get(
                StateAddress(user, gathering_service.SETTLEMENT_STATE, started.session_id)
            )
            assert record.value["结算单位"] == expected_units
            labor_count = 1 + int(with_companion)
            assert record.value["采集单位"] == labor_count
            (summary,) = record.value["用户结果"]
            assert sum(item["数量"] for item in summary["收获"]) == expected_units * labor_count
            assert await core.database.get(StateAddress(user, "gathering_pity", kind)) is None

            if expected_units:
                from launch.adapter.qq_protocol.render import render_qq_message
                from launch.message_events import snapshot_from_message
                from message import render_local_message

                (reply,) = result.replies
                local = render_local_message(reply.message)
                qq = render_qq_message(reply.message)
                if local.kind == "text":
                    assert local.content == qq["content"]
                else:
                    assert local.content == qq["markdown"]["content"]
                assert summary["道侣编号"] == "500001"
                links = {item.data for item in snapshot_from_message(reply.message).interactions
                         if item.kind == "command_link"}
                assert {f"查看 {user}", "查看 500001"} <= links
                assert {f"查看 {row['品级']}{row['编号']}" for row in summary["收获"]} <= links
                for link in ("查看 500001", f"查看 {user}"):
                    detail = await dispatch_local_message(game_user_id=user, raw_message=link)
                    assert detail.matched
                    (message,) = detail.replies
                replay = await core.gathering.settle(kind, user, ending.request_id, now=clock)
                assert replay.replayed and replay.settlement_count == expected_units * labor_count

        asyncio.run(run())
    finally:
        unregister_game_access_guard()


@pytest.mark.parametrize(("elapsed", "expected"), [(9, 0), (10, 2)])
def test_active_gathering_unlocks_one_unit_after_ten_seconds(
    services, monkeypatch, elapsed, expected,
):
    core = services.core
    modes = core.gathering._modes
    monkeypatch.setitem(modes, "采药", replace(modes["采药"], drop_percent=100))

    async def run():
        users = await _prepare(services, "采药", count=1)
        await _start(core, "采药", _command("采药", users))
        settlement = await _settle(
            core, "采药", users[0], now=START + timedelta(seconds=elapsed)
        )
        assert settlement.settlement_count == expected
        assert settlement.total_quantity == expected

    asyncio.run(run())


def test_legacy_gathering_settlement_can_be_replayed(services):
    async def run():
        core = services.core
        (user,) = await _prepare(services, "采药", count=1)
        acquire = await core.innate_treasure.plan_acquire(user, "540019")
        await _commit(core, user, "acquire-treasure", (acquire.operation,))
        equip = await core.innate_treasure.plan_equip(user, "540019")
        await _commit(core, user, "equip-treasure", (equip.operation,))
        started = await _start(core, "采药", _command("采药", (user,)))
        ending = START + timedelta(seconds=10)
        settled = await _settle(core, "采药", user, now=ending)
        address = StateAddress(user, gathering_service.SETTLEMENT_STATE, started.session_id)
        record = await core.database.get(address)
        previous_shape = dict(record.value)
        previous_shape["完成轮数"] = previous_shape.pop("结算单位")
        previous_shape["最多轮数"] = previous_shape.pop("最多单位数")
        previous_shape.pop("采集单位")
        (saved,) = record.value["用户结果"]
        assert saved["灵宝增益比例"] == 0.35
        assert "结果" not in saved["先天灵宝"]
        old_summary = "采药收获提高35%，每种最低增加1份"
        previous_shape["用户结果"] = [{
            **{key: value for key, value in saved.items() if key not in {"道侣编号", "灵宝增益比例"}},
            "先天灵宝": {**saved["先天灵宝"], "结果": old_summary},
        }]
        await _commit(core, user, "old-gathering-archive", (
            StateMutation(user, gathering_service.SETTLEMENT_STATE,
                          started.session_id, previous_shape, record.version),
        ))

        replay = await _settle(core, "采药", user, now=ending)
        assert replay.labor_count == 2
        (user_summary,) = settled.users
        assert user_summary.assisting_companion_id == "500001"
        assert replay == replace(settled, replayed=True, users=(
            replace(user_summary, assisting_companion_id="", treasure_ratio=None,
                    treasure_activation=replace(user_summary.treasure_activation, summary=old_summary)),
        ))
        from plugins.xiuxian.game.cmd.行动.gathering_reply import settlement_values
        from plugins.xiuxian.game.md_branch import render_branch

        text = render_branch("采集-结束", settlement_values(services.features.caiyao, replay))
        pass  # 文本不设断言
        assert old_summary in text
        assert user_summary.minimum_treasure_bonus == 1
        pass  # 文本不设断言
        zero_bonus = replace(settled, users=(replace(user_summary, treasure_ratio=0.0),))
        text = render_branch("采集-结束", settlement_values(services.features.caiyao, zero_bonus))
        treasure_line = next(line for line in text.splitlines() if line.startswith("> 灵宝:"))
        assert treasure_line.endswith("&enter=false&reply=false)")

    asyncio.run(run())


async def _states(core, users):
    return tuple([await core.database.list_for_user(owner) for owner in users])


def test_startup_recovers_active_gathering_without_releasing_hosted_activity(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    register_game_access_guard()
    try:
        async def run():
            core = services.core
            active, hosted = await _prepare(services, "采药", companion=False)
            await _start(core, "采药", _command("采药", (active,)))
            plan = await core.hosting.start(hosted, "host-start", ("采药", "采药"), now=START)
            execution = await core.hosting.claim_execution(plan.session_id, now=START)
            result = await dispatch_local_message(
                game_user_id=hosted, raw_message=execution.command, event_id=execution.request_id,
            )
            assert result.matched and await core.hosting.verify_execution(execution)
            await core.hosting.complete_execution(execution, success=True, now=START)
            active_before = await core.player_state.current(active)
            hosted_before = await core.player_state.current(hosted)
            behavior_id = core.gathering.mode_status("采药").state_id
            assert active_before.states["行为"].state_id == hosted_before.states["行为"].state_id == behavior_id
            expected = await core.player_state.plan_finish_behavior(active, snapshot=active_before)
            plan_before = await core.hosting.current(hosted)
            addresses_before = await _states(core, (active, hosted))

            await app.recover_active_actions()

            active_after = await core.player_state.current(active)
            assert active_after.states["行为"].state_id == expected.current_state_id
            assert await core.player_state.current(hosted) == hosted_before
            assert await core.hosting.current(hosted) == plan_before
            addresses_after = await _states(core, (active, hosted))
            assert addresses_after[1] == addresses_before[1]
            assert tuple(row for row in addresses_after[0] if row.address.state_type != "player_state") == tuple(
                row for row in addresses_before[0] if row.address.state_type != "player_state"
            )
            await app.recover_active_actions()
            assert await _states(core, (active, hosted)) == addresses_after

        asyncio.run(run())
    finally:
        unregister_game_access_guard()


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
        if phase == "start":
            # 真实并发移动必须使整组开始失败，不能把旧地点快照带入活动。
            users = await _prepare(services, kind, companion=False)
            saved = await _states(core, users)
            origin = await core.location.current(users[1])
            destination = (origin.xy[0] + 1, origin.xy[1])
            async def move_before_start(command):
                if command.business_type == _business(kind, "start"):
                    await core.location.move(LocationMoveCommand(
                        users[1], "source-move", origin.xy, destination))
                return await commit(command)
            monkeypatch.setattr(core.database, "commit", move_before_start)
            with pytest.raises(ERRORS):
                await _start(core, kind, _command(kind, users, "source-start"))
            assert await _states(core, users) == saved
            assert (await core.location.current(users[1])).xy == destination
            assert await core.database.committed_transaction(users[0], "source-start") is None
            if kind == "采药":
                monkeypatch.setattr(core.database, "commit", commit)
                users = await _prepare(services, kind, count=1, companion=False)
                user = users[0]
                # 未入宗人物没有宗门贡献守卫，必须由本场准入保护角色资源。
                saved_after_resource = None
                async def drain_before_start(command):
                    nonlocal saved_after_resource
                    if command.business_type == "采药开始":
                        plan = await core.character.plan_battle_settlement(user, health=0, spirit=0, soul=0)
                        await commit(TransactionCommand(user, "resource", "判据准备", plan.operations, {}))
                        saved_after_resource = await _states(core, users)
                    return await commit(command)
                monkeypatch.setattr(core.database, "commit", drain_before_start)
                with pytest.raises(GatheringError):
                    await _start(core, kind, _command(kind, users, "resource-start"))
                assert saved_after_resource is not None
                assert await _states(core, users) == saved_after_resource
                assert await core.database.committed_transaction(user, "resource-start") is None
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


def test_delayed_gathering_settlement_stays_bound_to_original_session(services):
    async def run():
        core = services.core
        users = await _prepare(services, "采药", count=1, companion=False)
        owner = users[0]
        gathering = core.gathering
        first = await _start(core, "采药", _command("采药", users, "start-first"))
        await gathering.settle("采药", owner, "settle-first", now=first.maximum_ends_at)
        second = await _start(
            core, "采药",
            _command("采药", users, "start-second", started_at=first.maximum_ends_at),
        )
        before = await _states(core, users)
        with pytest.raises(GatheringConflictError):
            await gathering.settle(
                "采药", owner, "first:到点", now=second.maximum_ends_at,
                expected_session_id=first.session_id,
            )
        assert await _states(core, users) == before
        assert await core.database.committed_transaction(owner, "first:到点") is None

        with pytest.raises(GatheringConflictError):
            await gathering.settle(
                "采药", owner, "settle-first", expected_session_id=second.session_id,
            )
        replay = await gathering.settle(
            "采药", owner, "settle-first", expected_session_id=first.session_id,
        )
        assert replay.replayed and replay.session_id == first.session_id
        assert await _states(core, users) == before

        settled = await gathering.settle(
            "采药", owner, "second:到点", now=second.maximum_ends_at,
            expected_session_id=second.session_id,
        )
        assert not settled.replayed and settled.session_id == second.session_id

    asyncio.run(run())


def test_cleanup_preserves_latest_running_and_replay_references_atomically(services, monkeypatch):
    from plugins.xiuxian.game.core.character import CharacterCreateCommand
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


def test_insight_names_resolve_category_and_grade_independently(services):
    feature = services.features.biguan
    for item, grade, category, grade_name in (
        ("411804", "01", "真意", "黄品"),
        ("403306", "02", "功法", "玄品"),
    ):
        assert feature.cultivation_names(item, grade, category) == (
            services.core.data.entity(category, item)["名称"], grade_name,
        )
