"""判据 宗门-109｜资源生产事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重、归属与灵田网页准入。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import json
import uuid


from dataclasses import replace


from datetime import datetime, timedelta, timezone


import pytest


from plugins.xiuxian.game import app
from plugins.xiuxian.game.web.lingtian import lingtian_data
# 用例要经聊天派发「灵田 选地形」：显式导入命令模块完成注册，不依赖其他判据先导入。
from plugins.xiuxian.game.cmd.宗门 import 灵田  # noqa: F401
from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import StateMutation


from plugins.xiuxian.game.core.location import LocationMissingError, SpaceChangeCommand


from plugins.xiuxian.game.core.sect_production import SectProductionError


COVERS = (
    "plugins/xiuxian/game/core/sect_production/",
    "plugins/xiuxian/game/core/asset/",
    "plugins/xiuxian/game/core/database/",
    "plugins/xiuxian/game/web/lingtian.py",
    "plugins/xiuxian/data/玩法/宗门/灵田/展示/网页文案/灵田.json",
    "plugins/xiuxian/game/cmd/宗门/production_md_reply.py",
    "plugins/xiuxian/game/features/zongmen_shengchan/service.py",
    "plugins/xiuxian/templates/宗门生产当前地形.md",
    "plugins/xiuxian/templates/宗门生产地形说明.md",
    "plugins/xiuxian/templates/宗门生产未开启.md",
    "plugins/xiuxian/templates/宗门生产首轮.md",
    "plugins/xiuxian/data/玩法/宗门/灵田/组件.json",
    "plugins/xiuxian/templates/灵田-地形.md",
    "plugins/xiuxian/templates/灵田-选地形.md",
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


def test_lingtian_web_uses_public_scope_and_domain_permissions(services, monkeypatch):
    monkeypatch.setattr(app, "_services", services)

    async def run():
        core = services.core
        user, other, sect, _ = await _prepare(core, "灵田")
        empty = json.loads((await lingtian_data()).body)
        pass  # 文本不设断言
        visibility = services.features.wangye
        await visibility.set_public(user, "web", True)
        assert (await lingtian_data(f"user:{other}")).status_code == 400
        await visibility.set_public(other, "web", True)
        before = await _facts(core, (user, other), sect)
        leader = json.loads((await lingtian_data(f"user:{user}")).body)
        assert leader["started"] and leader["terrains"] and not leader["notice"]
        pass  # 文本不设断言
        assert leader["usual"] == ["灵田", "灵田 收取", "灵田 选地形"]
        from launch.adapter import dispatch_local_message
        from launch.adapter.qq_protocol.render import render_qq_message

        async def chat(command):
            result = await dispatch_local_message(game_user_id=user, raw_message=command)
            assert result.matched
            (reply,) = result.replies
            return reply.message.content

        assert leader["terrain_kind"] == "灵植"
        member_response = await lingtian_data(f"user:{other}")
        assert member_response.status_code == 400
        member = json.loads(member_response.body)
        assert member["error"]
        assert await _facts(core, (user, other), sect) == before
        pool = leader["terrains"][0]
        chosen = await chat(leader["terrain_commands"][pool])
        selected = json.loads((await lingtian_data(f"user:{user}")).body)
        assert selected["terrain"] == pool
        assert selected["terrain_kind"] == "灵植"
        assert selected["usual"][-1] == "灵田 清地形"

        async def missing_location(_user):
            raise LocationMissingError("内部诊断")

        with monkeypatch.context() as patch:
            patch.setattr(core.location, "current", missing_location)
            missing = json.loads((await lingtian_data(f"user:{user}")).body)
        pass  # 文本不设断言
        assert not missing["usual"] and not missing["terrain_commands"]

    asyncio.run(run())
