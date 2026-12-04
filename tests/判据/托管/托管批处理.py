"""判据 托管-201｜托管批处理

域：托管
规则来源：plugins/xiuxian/data/玩法/行动/托管/规则/托管.json 与托管说明。
判什么：连续同名活动合批、跨活动切批、每批十个单位上限、24h剩余按整单位取整、
        取消或到期时退出当前行为、24项上限与不足一个单位不补足。
不判什么：具体文案、单卡产出、QQ 真实推送、活动自身的结算细节。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from plugins.xiuxian.game import app
from plugins.xiuxian.game.cmd.access_guard import (
    is_hosting,
    register_game_access_guard,
    unregister_game_access_guard,
)
from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand
from plugins.xiuxian.game.core.database import StateAddress
from plugins.xiuxian.game.core.gathering.service import PITY_STATE
from plugins.xiuxian.game.core.hosting import HostingError
from plugins.xiuxian.game.core.player_state import StateTransitionCommand
from launch.adapter import dispatch_local_message
from launch.adapter.qq_protocol.render import render_qq_message
from message import render_local_message

COVERS = (
    "plugins/xiuxian/game/core/hosting/",
    "plugins/xiuxian/data/玩法/行动/托管/规则/托管.json",
    "plugins/xiuxian/game/cmd/access_guard.py",
    "plugins/xiuxian/game/features/command_admission.py",
    "plugins/xiuxian/game/cmd/行动/gathering.py",
    "plugins/xiuxian/game/cmd/行动/gathering_reply.py",
    "plugins/xiuxian/game/features/_gathering/",
    "plugins/xiuxian/templates/守卫-状态拒绝.md",
    "plugins/xiuxian/templates/采集-进行中.md",
    "plugins/xiuxian/templates/采集-开始.md",
    "plugins/xiuxian/game/features/biguan/service.py",
    "plugins/xiuxian/game/features/tanxian/service.py",
    "plugins/xiuxian/game/cmd/行动/闭关/__init__.py",
    "plugins/xiuxian/game/cmd/行动/闭关/reply.py",
    "plugins/xiuxian/game/cmd/行动/探险/__init__.py",
    "plugins/xiuxian/game/cmd/行动/探险/reply.py",
    "plugins/xiuxian/templates/闭关-进行中.md",
    "plugins/xiuxian/templates/闭关-开始.md",
    "plugins/xiuxian/templates/探险-进行中.md",
    "plugins/xiuxian/templates/探险-开始.md",
)

NOW = datetime(2026, 11, 18, tzinfo=timezone.utc)
DAY = 86400
UNIT = 300


async def _people(core, count=1):
    suffix = uuid.uuid4().hex[:8]
    users = []
    for index in range(count):
        user = f"hosting-batch-{suffix}-{index}"
        name = "托管批" + "".join(
            chr(ord("甲") + int(char, 16)) for char in suffix
        ) + chr(ord("甲") + index)
        await core.character.create(
            CharacterCreateCommand(user, f"create-{index}", name, "男", (15, 17), "")
        )
        users.append(user)
    return tuple(users)


def test_same_activities_merge_one_start_and_one_end(services):
    async def run():
        core = services.core
        (user,) = await _people(core)
        session = await core.hosting.start(
            user, "host-merge", ("采药", "采药", "采矿"), now=NOW
        )
        execution = await core.hosting.claim_execution(session.session_id, now=NOW)
        assert execution is not None
        assert (execution.phase, execution.command, execution.units) == (
            "执行开始",
            "采药",
            2,
        )
        current = await core.hosting.current(user)
        assert current.batch_units == 2

        started = await core.hosting.complete_execution(
            execution, success=True, now=NOW
        )
        assert started.phase == "待结束"
        assert started.next_trigger_at == NOW + timedelta(seconds=2 * UNIT)

        ending = await core.hosting.claim_execution(
            session.session_id, now=NOW + timedelta(seconds=2 * UNIT)
        )
        assert ending is not None
        assert (ending.phase, ending.command, ending.units) == (
            "执行结束",
            "结束采药",
            2,
        )
        ended = await core.hosting.complete_execution(
            ending, success=True, now=NOW + timedelta(seconds=2 * UNIT)
        )
        assert ended.batch_units == 0
        assert ended.phase == "待开始"
        assert ended.remaining_activities == {"采药": 0, "采矿": 1}
        assert ended.previous_activity == "采药"

    asyncio.run(run())


def test_different_activities_always_start_a_new_batch(services):
    async def run():
        core = services.core
        (user,) = await _people(core)
        session = await core.hosting.start(
            user, "host-split", ("采药", "采矿"), now=NOW
        )
        first = await core.hosting.claim_execution(session.session_id, now=NOW)
        assert (first.command, first.units) == ("采药", 1)
        await core.hosting.complete_execution(first, success=True, now=NOW)

        ending = await core.hosting.claim_execution(
            session.session_id, now=NOW + timedelta(seconds=UNIT)
        )
        assert ending is not None and ending.phase == "执行结束"
        ended = await core.hosting.complete_execution(
            ending, success=True, now=NOW + timedelta(seconds=UNIT)
        )
        assert ended.remaining_activities == {"采药": 0, "采矿": 1}
        assert ended.previous_activity == "采药"

        second = await core.hosting.claim_execution(
            session.session_id, now=NOW + timedelta(seconds=UNIT)
        )
        assert (second.command, second.units) == ("采矿", 1)

    asyncio.run(run())


def test_batch_units_are_capped_at_ten(services):
    async def run():
        core = services.core
        (user,) = await _people(core)
        session = await core.hosting.start(
            user, "host-cap", tuple(["采药"] * 12), now=NOW
        )
        assert core.hosting.status().maximum_batch_units == 10
        execution = await core.hosting.claim_execution(session.session_id, now=NOW)
        assert execution is not None and execution.units == 10
        started = await core.hosting.complete_execution(
            execution, success=True, now=NOW
        )
        assert started.next_trigger_at == NOW + timedelta(seconds=10 * UNIT)
        assert started.batch_units == 10

    asyncio.run(run())


def test_batch_units_follow_remaining_time_floor(services):
    async def run():
        core = services.core
        long_user, short_user = await _people(core, 2)

        long_session = await core.hosting.start(
            long_user, "host-long", tuple(["采药"] * 12), now=NOW
        )
        limited = await core.hosting.claim_execution(
            long_session.session_id,
            now=NOW + timedelta(seconds=DAY - 11 * 60),
        )
        assert limited is not None and limited.units == 2

        short_session = await core.hosting.start(
            short_user, "host-short", tuple(["采药"] * 12), now=NOW
        )
        assert (
            await core.hosting.claim_execution(
                short_session.session_id,
                now=NOW + timedelta(seconds=DAY - 4 * 60),
            )
            is None
        )
        assert await core.hosting.current(short_user) is None
        latest = await core.hosting.latest(short_user)
        assert latest.status == "已到期"
        state = await core.player_state.current(short_user)
        assert state.states["控制"].state_id == "520008"
        assert state.states["行为"].state_id == "520001"

    asyncio.run(run())


def test_single_activity_count_resets_after_one_cycle(services):
    async def run():
        core = services.core
        (user,) = await _people(core)
        session = await core.hosting.start(user, "host-loop", ("采药",), now=NOW)
        execution = await core.hosting.claim_execution(session.session_id, now=NOW)
        assert execution is not None and execution.units == 1
        await core.hosting.complete_execution(execution, success=True, now=NOW)

        ending = await core.hosting.claim_execution(
            session.session_id, now=NOW + timedelta(seconds=UNIT)
        )
        ended = await core.hosting.complete_execution(
            ending, success=True, now=NOW + timedelta(seconds=UNIT)
        )
        assert ended.cycle_count == 1
        assert ended.remaining_activities == {"采药": 1}

    asyncio.run(run())


@pytest.mark.parametrize(
    ("fault", "notice"),
    (
        ("metadata", "游戏命令缺少状态守卫规则。"),
        ("receipt", "状态检查失败，请稍后重试。"),
        ("authorization", "状态检查失败，请稍后重试。"),
    ),
)
def test_gathering_guard_failures_block_dispatch(services, monkeypatch, fault, notice):
    from launch.adapter.local import LocalEventHandler
    from plugins.xiuxian.game.cmd.行动.采药 import gathering

    async def fail(*_args, **_kwargs):
        raise RuntimeError("守卫内部诊断")

    async def unexpected(*_args, **_kwargs):
        pytest.fail("被守卫拒绝的采药命令进入了业务")

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    monkeypatch.setattr(gathering, "render", unexpected)

    async def run():
        core = services.core
        (user,) = await _people(core)
        before = await core.player_state.current(user)
        request = f"gathering-guard-{fault}"
        with monkeypatch.context() as patch:
            if fault == "metadata":
                match_event = LocalEventHandler._match_event

                async def match_without_rule(event):
                    matches = await match_event(event)
                    for item in matches:
                        patch.delitem(item.rule.metadata, "guard_rule")
                    return matches

                patch.setattr(LocalEventHandler, "_match_event", staticmethod(match_without_rule))
            elif fault == "receipt":
                patch.setattr(core.database, "committed_transaction", fail)
            else:
                patch.setattr(core.player_state, "authorize", fail)

            result = await dispatch_local_message(
                game_user_id=user, raw_message="采药", event_id=request,
            )

        assert result.matched
        (reply,) = result.replies
        local = render_local_message(reply.message)
        qq = render_qq_message(reply.message)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        pass  # 文本不设断言
        assert await core.player_state.current(user) == before
        assert await core.database.committed_transaction(user, request) is None

    register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        unregister_game_access_guard()


def test_hosting_start_does_not_touch_pity(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    register_game_access_guard()
    try:
        async def run():
            core = services.core
            (user,) = await _people(core)
            session = await core.hosting.start(
                user, "host-pity", ("采药",), now=NOW
            )
            execution = await core.hosting.claim_execution(
                session.session_id, now=NOW
            )
            assert execution is not None
            assert await is_hosting(user) is True
            result = await dispatch_local_message(
                game_user_id=user,
                raw_message="采药",
                event_id=execution.request_id,
            )
            assert result.matched
            (reply,) = result.replies
            local = render_local_message(reply.message)
            qq = render_qq_message(reply.message)
            if local.kind == "text":
                assert local.content == qq["content"]
            else:
                assert local.content == qq["markdown"]["content"]
            assert '{{' not in local.content
            assert await core.hosting.verify_execution(execution)
            before = await core.player_state.current(user)
            plan = await core.hosting.current(user)
            for command in ("采药", "采矿", "闭关", "结束采药"):
                request = f"host-manual-{command}"
                manual = await dispatch_local_message(
                    game_user_id=user, raw_message=command, event_id=request
                )
                assert manual.matched
                (reply,) = manual.replies
                local = render_local_message(reply.message)
                qq = render_qq_message(reply.message)
                if local.kind == "text":
                    assert local.content == qq["content"]
                else:
                    assert local.content == qq["markdown"]["content"]
                if command == "采药":
                    pass
                else:
                    pass
                assert await core.player_state.current(user) == before
                assert await core.hosting.current(user) == plan
                assert await core.database.committed_transaction(user, request) is None

            # 托管开始不读写保底状态；主动开始才累计「连续落空」。
            assert (
                await core.database.get(StateAddress(user, PITY_STATE, "采药"))
                is None
            )

        asyncio.run(run())
    finally:
        unregister_game_access_guard()


@pytest.mark.parametrize(
    ("activity", "end_command", "feature_name", "expected_notice"),
    (
        ("闭关", "出关", "biguan", "由托管计划统一出关"),
        ("探险", "结束探险", "tanxian", "由托管计划统一结算"),
    ),
)
def test_hosted_activity_progress_is_read_only(
    services, monkeypatch, activity, end_command, feature_name, expected_notice
):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, command, request):
        result = await dispatch_local_message(game_user_id=user, raw_message=command, event_id=request)
        assert result.matched
        (reply,) = result.replies
        local = render_local_message(reply.message)
        qq = render_qq_message(reply.message)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        return local

    async def run():
        core = services.core
        (user,) = await _people(core)
        session = await core.hosting.start(user, "host-progress-plan", (activity,), now=NOW)
        execution = await core.hosting.claim_execution(session.session_id, now=NOW)
        assert execution is not None
        started = await dispatch(user, activity, execution.request_id)
        if activity == "闭关":
            pass  # 文本不设断言
        else:
            pass
        assert await core.hosting.verify_execution(execution)
        await core.hosting.complete_execution(execution, success=True, now=NOW)
        state = await core.player_state.current(user)
        plan = await core.hosting.current(user)

        async def unexpected_start(*_args, **_kwargs):
            pytest.fail("托管进度查询进入了可启动活动的路径")

        feature = getattr(services.features, feature_name)
        monkeypatch.setattr(feature, "enter_bare", unexpected_start)
        viewed = await dispatch(user, activity, "host-progress-view")
        blocked = await dispatch(user, end_command, "host-progress-end")
        assert await core.player_state.current(user) == state
        assert await core.hosting.current(user) == plan
        assert await core.database.committed_transaction(user, "host-progress-view") is None
        assert await core.database.committed_transaction(user, "host-progress-end") is None

        # 模拟活动已结束后查询不到进度，原开始事件仍只读已提交回执。
        async def no_active_progress(_user):
            from plugins.xiuxian.game.features.biguan.failures import NotRetreating
            from plugins.xiuxian.game.features.tanxian.failures import NoActiveExploration

            if activity == "探险":
                raise NoActiveExploration()
            raise NotRetreating()

        monkeypatch.setattr(feature, "progress", no_active_progress)
        replayed = await dispatch(user, activity, execution.request_id)
        assert replayed == started
        assert await core.player_state.current(user) == state
        assert await core.hosting.current(user) == plan

    register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        unregister_game_access_guard()


def test_cancel_releases_active_behavior_to_idle(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    register_game_access_guard()
    try:
        async def run():
            core = services.core
            (user,) = await _people(core)
            before = await core.player_state.current(user)
            idle = before.states["行为"].state_id
            session = await core.hosting.start(
                user, "host-cancel", ("闭关",), now=NOW
            )
            execution = await core.hosting.claim_execution(
                session.session_id, now=NOW
            )
            assert execution is not None
            result = await dispatch_local_message(
                game_user_id=user,
                raw_message=execution.command,
                event_id=execution.request_id,
            )
            assert result.matched
            assert await core.hosting.verify_execution(execution)
            await core.hosting.complete_execution(execution, success=True, now=NOW)
            active = await core.player_state.current(user)
            assert active.states["行为"].state_id == "520003"

            cancelled = await core.hosting.cancel(user, "host-cancel-end")
            assert cancelled.status == "已取消"
            released = await core.player_state.current(user)
            assert released.states["行为"].state_id == idle
            assert released.states["控制"].state_id == "520008"
            assert released.states["控制"].context == {}
            assert await core.hosting.current(user) is None

        asyncio.run(run())
    finally:
        unregister_game_access_guard()


def test_cancel_keeps_unrelated_behavior(services):
    async def run():
        core = services.core
        (user,) = await _people(core)
        session = await core.hosting.start(
            user, "host-rest", ("闭关",), now=NOW
        )
        state = await core.player_state.current(user)
        await core.player_state.transition(
            StateTransitionCommand(
                user,
                "host-rest-prep",
                "行为",
                "520002",
                {},
                expected_version=state.version,
            )
        )
        cancelled = await core.hosting.cancel(user, "host-rest-end")
        assert cancelled.status == "已取消"
        released = await core.player_state.current(user)
        assert released.states["行为"].state_id == "520002"
        assert released.states["控制"].state_id == "520008"
        assert await core.hosting.current(user) is None

    asyncio.run(run())


def test_cancel_keeps_autonomous_followers_same_activity(services):
    async def run():
        core = services.core
        leader, follower = await _people(core, 2)
        await core.team.invite(leader, follower, "invite")
        await core.team.accept(follower, "accept")
        await core.hosting.start(leader, "host", ("闭关",), now=NOW)
        await core.player_state.transition(
            StateTransitionCommand(follower, "release", "控制", "520008", {})
        )
        await core.player_state.transition(
            StateTransitionCommand(
                follower, "retreat", "行为", "520003",
                {"发起者": follower, "闭关编号": "independent-retreat"},
            )
        )
        before = await core.player_state.current(follower)

        cancelled = await core.hosting.cancel(leader, "cancel")

        assert cancelled.status == "已取消"
        assert await core.player_state.current(follower) == before

    asyncio.run(run())


def test_expire_releases_active_behavior_to_idle(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})
    register_game_access_guard()
    try:
        async def run():
            core = services.core
            (user,) = await _people(core)
            before = await core.player_state.current(user)
            idle = before.states["行为"].state_id
            session = await core.hosting.start(
                user, "host-expire", ("闭关",), now=NOW
            )
            execution = await core.hosting.claim_execution(
                session.session_id, now=NOW
            )
            assert execution is not None
            result = await dispatch_local_message(
                game_user_id=user,
                raw_message=execution.command,
                event_id=execution.request_id,
            )
            assert result.matched
            assert await core.hosting.verify_execution(execution)
            await core.hosting.complete_execution(execution, success=True, now=NOW)
            active = await core.player_state.current(user)
            assert active.states["行为"].state_id == "520003"

            ending = await core.hosting.claim_execution(
                session.session_id, now=NOW + timedelta(seconds=DAY)
            )
            assert ending is not None and ending.phase == "执行结束"
            finished = await core.hosting.complete_execution(
                ending, success=True, now=NOW + timedelta(seconds=DAY)
            )
            assert finished.status == "已到期"
            released = await core.player_state.current(user)
            assert released.states["行为"].state_id == idle
            assert released.states["控制"].state_id == "520008"
            assert await core.hosting.current(user) is None

        asyncio.run(run())
    finally:
        unregister_game_access_guard()


def test_player_example_eighteen_units_run_in_three_batches(services):
    async def run():
        core = services.core
        (user,) = await _people(core)
        activities = ("采药",) * 6 + ("采矿",) * 6 + ("探险",) * 6
        session = await core.hosting.start(
            user, "host-example", activities, now=NOW
        )
        clock = NOW
        for activity in ("采药", "采矿", "探险"):
            started = await core.hosting.claim_execution(
                session.session_id, now=clock
            )
            assert (started.activity, started.units) == (activity, 6)
            await core.hosting.complete_execution(
                started, success=True, now=clock
            )
            clock += timedelta(seconds=6 * UNIT)
            ending = await core.hosting.claim_execution(
                session.session_id, now=clock
            )
            assert (ending.activity, ending.units) == (activity, 6)
            await core.hosting.complete_execution(
                ending, success=True, now=clock
            )
        current = await core.hosting.current(user)
        assert (current.current_index, current.cycle_count) == (0, 1)

    asyncio.run(run())


def test_plan_accepts_twenty_four_activities_and_rejects_more(services):
    async def run():
        core = services.core
        (user,) = await _people(core)
        session = await core.hosting.start(
            user, "host-24", tuple(["采药"] * 24), now=NOW
        )
        assert len(session.activities) == 24
        with pytest.raises(HostingError, match="too_many_activities"):
            await core.hosting.start(user, "host-25", tuple(["采药"] * 25), now=NOW)

    asyncio.run(run())
