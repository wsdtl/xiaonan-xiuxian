"""判据 宗门-109｜资源生产事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重与归属。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


from dataclasses import replace


from datetime import datetime, timedelta, timezone


import pytest


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import StateMutation


from plugins.xiuxian.game.core.location import SpaceChangeCommand


from plugins.xiuxian.game.core.sect_production import SectProductionError
from plugins.xiuxian.game.core.sect_production.plan import plan_production_cycles


def test_production_cycle_plan_keeps_cursor_and_cap() -> None:
    last = datetime(2026, 1, 1, tzinfo=timezone.utc)
    plan = plan_production_cycles(
        last=last, current=last + timedelta(seconds=950),
        period_seconds=300, catch_up_limit=2, sequence=5,
    )
    assert (plan.elapsed_cycles, plan.settled_cycles) == (3, 2)
    assert plan.sequence_after == 8
    assert plan.settled_at == last + timedelta(seconds=900)
    assert plan.remaining_seconds == 250
    exact = plan_production_cycles(
        last=last, current=last + timedelta(seconds=300),
        period_seconds=300, catch_up_limit=2,
    )
    assert (exact.elapsed_cycles, exact.remaining_seconds) == (1, 300)


COVERS = (
    "plugins/xiuxian/game/core/sect_production/",
    "plugins/xiuxian/game/core/asset/",
    "plugins/xiuxian/game/core/database/",
    "plugins/xiuxian/game/cmd/宗门/production_reply.py",
    "plugins/xiuxian/game/features/zongmen_shengchan/service.py",
    "plugins/xiuxian/templates/宗门生产当前地形.md",
    "plugins/xiuxian/templates/宗门生产地形说明.md",
    "plugins/xiuxian/templates/宗门生产未开启.md",
    "plugins/xiuxian/templates/宗门生产首轮.md",
    "plugins/xiuxian/data/玩法/宗门/灵田/组件.json",
    "plugins/xiuxian/templates/灵田-地形.md",
    "plugins/xiuxian/templates/灵田-选地形.md",
    "plugins/xiuxian/templates/灵脉-地形.md",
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


@pytest.mark.parametrize("kind", KINDS)
def test_selected_terrain_opens_shared_head_menu(services, monkeypatch, kind):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from launch.message_events import snapshot_from_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def run():
        core = services.core
        user, other, sect, _ = await _prepare(core, kind)
        terrain = services.features.zongmen_shengchan.terrain_options(kind)[0]

        async def links(command, event=""):
            result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=event)
            assert result.matched_count == 1
            (reply,) = result.replies
            assert render_qq_message(reply.message)["markdown"]["content"] == reply.message.content
            return snapshot_from_message(reply.message).interactions

        changed = await links(f"{kind} 选地形 {terrain}", "choose-terrain")
        branch = f">{kind} 选地形|清地形"
        (entry,) = [link for link in changed if link.data == branch]
        assert entry.behavior == "send"
        before = await _facts(core, (user, other), sect)
        choices = await links(entry.data)
        assert [(link.data, link.behavior) for link in choices] == [
            (f"{kind} 选地形", "fill"), (f"{kind} 清地形", "fill"),
        ]
        assert await _facts(core, (user, other), sect) == before
        cleared = await links(choices[1].data, "clear-terrain")
        assert any(link.data == f"{kind} 选地形" and link.behavior == "fill" for link in cleared)
        assert await core.database.committed_transaction(user, "clear-terrain") is not None

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()


@pytest.mark.parametrize("kind", KINDS)
def test_rollback_and_concurrent_identical_request(services, monkeypatch, kind):
    async def run():
        core = services.core
        user, other, sect, period = await _prepare(core, kind)
        p = core.sect_production
        async def perform():
            now = T0+timedelta(seconds=period*2+31)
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
