"""判据 角色-159｜生育求子传位边界

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import pytest


COVERS = (
    "plugins/xiuxian/game/cmd/特殊地点/妇产科医院/",
    "plugins/xiuxian/templates/生育-成功.md",
    "plugins/xiuxian/templates/生育-失败.md",
    "plugins/xiuxian/templates/求子-邀请.md",
    "plugins/xiuxian/templates/求子-待办.md",
    "plugins/xiuxian/templates/求子-回应.md",
    "plugins/xiuxian/templates/求子-失败.md",
'plugins/xiuxian/game/core/character/', 'plugins/xiuxian/game/core/bloodline/', 'plugins/xiuxian/game/core/asset/', 'plugins/xiuxian/game/core/database/', 'plugins/xiuxian/game/features/hunpei/', 'plugins/xiuxian/game/features/xuemai/',
    "plugins/xiuxian/game/cmd/修行/血脉/__init__.py",
    "plugins/xiuxian/templates/血脉-页面.md",
    "plugins/xiuxian/templates/血脉-格式错误.md",
    "plugins/xiuxian/templates/血脉-失败.md",
    "plugins/xiuxian/templates/传位-格式错误.md",
    "plugins/xiuxian/templates/传位-失败.md",
    "plugins/xiuxian/templates/传位-成功.md",
)


ALWAYS = False


from dataclasses import replace


from datetime import datetime, timezone


import uuid


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.asset import InventoryAdjustment


from plugins.xiuxian.game.core.database import StateMutation, TransactionCommand


from plugins.xiuxian.game.core.companion.service import _instance_value


from plugins.xiuxian.game.features.hunpei import HunpeiError


async def _person(services, gender="男"):
    core = services.core
    suffix = uuid.uuid4().hex[:10]
    game_user_id = "birth-" + suffix
    name = "生育" + "".join(chr(0x4e00 + int(char, 16)) for char in suffix)
    await core.character.create(CharacterCreateCommand(game_user_id, "create", name, gender, (52, 35), ""))
    plan = await core.asset.plan_inventory_changes(game_user_id, (InventoryAdjustment("160001", "", 3),))
    await core.database.commit(TransactionCommand(game_user_id, "grant", "判据准备", plan.operations, {}))
    return game_user_id


async def _mate(services, game_user_id, gender):
    core = services.core
    definition = next(core.companion.definition(f"50{index:04d}") for index in range(1, 56)
        if core.companion.definition(f"50{index:04d}").gender != gender
        and (gender == "男" or core.companion.definition(f"50{index:04d}").race != "人族"))
    instance = core.companion._new_instance(definition, None)
    await core.database.commit(TransactionCommand(game_user_id, "mate", "判据准备", (
        StateMutation(game_user_id, "companion_active", "main", {"道侣编号": definition.companion_id}, 0),
        StateMutation(game_user_id, "companion_instance", definition.companion_id, _instance_value(instance, core.forging), 0),
        StateMutation(game_user_id, "companion_relation", definition.companion_id,
            {"当前好感": 100, "首次圆满时间": None, "首次邀约时间": datetime.now(timezone.utc).isoformat(), "赠礼累计": {}}, 0),
    ), {}))
    return definition


async def _facts(core, game_user_id):
    return (tuple((row.address.state_type, row.address.state_key, row.value, row.version)
                  for row in await core.database.list_for_user(game_user_id)), await core.location.current(game_user_id))


def test_birth_last_write_failure_rolls_back_genealogy_inventory_and_mate_dna(services, monkeypatch):
    async def run():
        core = services.core
        game_user_id = await _person(services)
        mate = await _mate(services, game_user_id, "男")
        before = await _facts(core, game_user_id)
        dna_before = await core.bloodline.companion_dna(mate.companion_id)
        commit = core.database.commit
        async def fail(command):
            if command.business_type == "婚配生育":
                command = replace(command, operations=command.operations + (StateMutation(game_user_id, "last", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(HunpeiError):
            await services.features.hunpei.birth(game_user_id, "birth")
        assert await _facts(core, game_user_id) == before
        assert await core.bloodline.companion_dna(mate.companion_id) == dna_before
        assert await core.database.committed_transaction(game_user_id, "birth") is None
        monkeypatch.setattr(core.database, "commit", commit)
        assert not (await services.features.hunpei.birth(game_user_id, "birth")).replayed
    asyncio.run(run())


def test_succession_failure_rolls_back_identity_dna_and_genealogy(services, monkeypatch):
    async def run():
        core = services.core; person = await _person(services)
        await _mate(services, person, "男")
        born = await services.features.hunpei.birth(person, "birth")
        before = await _facts(core, person); commit = core.database.commit
        async def fail(command):
            if command.business_type == "血脉传位":
                command = replace(command, operations=command.operations + (StateMutation(person, "last", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        from plugins.xiuxian.game.features.xuemai import XuemaiError
        with pytest.raises(XuemaiError):
            await services.features.xuemai.succession(person, born.newborn.code, "succession")
        assert await _facts(core, person) == before
    asyncio.run(run())


def test_birth_invitation_admission_and_delivery_are_guarded(services, monkeypatch):
    """邀请留临时库，身份竞争拒绝发起；交割失败释放认领且不生第二个孩子。"""
    from plugins.xiuxian.game.core.database import StateAddress
    from plugins.xiuxian.game.core.player_state import StateTransitionCommand
    from plugins.xiuxian.game.features.hunpei.store import PENDING

    async def run():
        core = services.core
        a, b = await _person(services, "男"), await _person(services, "女")
        target = (await core.character.profile(b)).name
        commit = core.database.commit

        async def race(command):
            if command.business_type == "发起求子":
                await core.player_state.transition(StateTransitionCommand(b, "busy", "行为", "520003", {"闭关编号": "probe"}))
            return await commit(command)

        monkeypatch.setattr(core.database, "commit", race)
        with pytest.raises(HunpeiError):
            await services.features.hunpei.ask(a, target, "ask")
        assert services.features.hunpei._requests.find("ask") is None
        assert await core.database.committed_transaction(a, "ask") is None
        monkeypatch.setattr(core.database, "commit", commit)
        await core.player_state.finish_behavior(b, "idle")
        asked = await services.features.hunpei.ask(a, target, "ask")
        assert await services.features.hunpei.ask(a, target, "ask") == asked
        with pytest.raises(HunpeiError):
            await services.features.hunpei.ask(a, "另一位修士", "ask")
        before = await _facts(core, a)
        assert await services.features.hunpei.pending(b)

        async def fail(command):
            if command.business_type == "婚配求子":
                command = replace(command, operations=(*command.operations, StateMutation(a, "failure", "main", {}, 999)))
            return await commit(command)

        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(HunpeiError):
            await services.features.hunpei.respond(b, "ask", True)
        assert await _facts(core, a) == before
        assert services.features.hunpei._requests.find("ask").status == PENDING
        assert await core.database.committed_transaction(a, "求子:ask") is None
        monkeypatch.setattr(core.database, "commit", commit)
        response = await services.features.hunpei.respond(b, "ask", True)
        assert response.result is not None
        assert await core.database.committed_transaction(a, "求子:ask") is not None
        import sqlite3, zlib, base64
        with sqlite3.connect(core.database.path) as database:
            packed = database.execute("SELECT changes_json FROM committed_requests WHERE game_user_id = ? AND request_id = ?", (a, "求子:ask")).fetchone()[0]
            stored = zlib.decompress(base64.b64decode(packed[3:])).decode("utf-8")
            assert "asker_name" not in stored and "target_game_user_id" not in stored and "claim_token" not in stored
            assert database.execute("SELECT 1 FROM committed_requests WHERE game_user_id = ? AND request_id = ?", (a, "ask")).fetchone() is None
        after = await _facts(core, a)
        with pytest.raises(HunpeiError):
            await services.features.hunpei.respond(b, "ask", True)
        assert await _facts(core, a) == after
        snapshot, value = await core.bloodline.genealogy_state(a)
        assert value["胎次"] == 1 and len(value["族谱"]) == 1
        assert await core.database.get(StateAddress("ask", "birth_request", "main")) is not None
    asyncio.run(run())


def test_genealogy_and_succession_registered_commands(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from message import render_local_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, command, event_id=""):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=event_id)
        assert result.matched
        (reply,) = result.replies
        local = render_local_message(reply.message)
        qq = render_qq_message(reply.message)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        return local.content

    async def run():
        user = await _person(services)
        core = services.core
        await dispatch(user, "血脉 无效参数")
        await dispatch(user, "血脉 族谱")
        await dispatch("bloodline-no-character", "传位 1")
        await dispatch(user, "传位")
        await _mate(services, user, "男")
        born = await services.features.hunpei.birth(user, "birth")
        code = born.newborn.code
        await dispatch(user, "血脉 族谱 无人")
        await dispatch(user, "传位 不存在")
        await dispatch(user, f"血脉 族谱 {code}")
        receipt = await dispatch(user, f"传位 {code}", "succession-md")
        pass  # 文本不设断言
        committed = await core.database.committed_transaction(user, "succession-md")
        before = await _facts(core, user)
        await dispatch(user, "传位 其他目标", "succession-md")
        assert await core.database.committed_transaction(user, "succession-md") == committed
        await dispatch(user, f"传位 {code}", "succession-md")
        assert await _facts(core, user) == before
        await dispatch(user, "血脉 族谱")

        snapshot = await core.bloodline.genealogy_snapshot(user)
        invalid = replace(snapshot, value={"族谱": []})
        get = core.database.get

        async def get_with_invalid_genealogy(address):
            if address == snapshot.address:
                return invalid
            return await get(address)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "get", get_with_invalid_genealogy)
            query = await dispatch(user, "血脉 族谱")
            pass  # 文本不设断言
            failure = await dispatch(user, f"传位 {code}", "invalid-genealogy")
            pass  # 文本不设断言
        assert await core.database.committed_transaction(user, "invalid-genealogy") is None
        assert await _facts(core, user) == before

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()



def test_special_location_registered_markdown_routes(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, text, event_id=""):
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=text, event_id=event_id)
        assert result.matched
        (reply,) = result.replies
        local = reply.message
        qq = render_qq_message(local)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        command = text.split()[0]
        if local.content.startswith(f"# {command}失败") or f"\n# {command}失败" in local.content:
            pass
        return local.content

    async def run():
        core = services.core
        a, b = await _person(services, "男"), await _person(services, "女")
        target = (await core.character.profile(b)).name
        await dispatch(b, "求子 待办")
        await dispatch(b, "求子 同意")
        await dispatch(a, f"求子 {target}", "md-refuse")
        await dispatch(a, "求子 同意 md-refuse")
        assert await core.database.committed_transaction(a, "求子:md-refuse") is None
        await dispatch(b, "求子 待办")
        await dispatch(b, "求子 拒绝 md-refuse")
        await dispatch(b, "求子 待办")
        await dispatch(a, f"求子 {target}", "md-agree")
        agreed = await dispatch(b, "求子 同意 md-agree")
        pass  # 文本不设断言
        assert await core.database.committed_transaction(a, "求子:md-agree")
        await dispatch(b, "求子 待办")
        before_birth = await _facts(core, b)
        await dispatch(b, "生育", "birth-without-mate")
        assert await core.database.committed_transaction(b, "birth-without-mate") is None
        assert await _facts(core, b) == before_birth
        await _mate(services, b, "女")
        born = await dispatch(b, "生育", "birth-md")
        pass  # 文本不设断言
        registered = await _facts(core, b)
        await dispatch(b, "生育", "birth-md")
        assert await _facts(core, b) == registered
        from plugins.xiuxian.game.md_branch import render_branch
        from message.md_templates import MarkdownTemplateError
        with pytest.raises(MarkdownTemplateError, match="请求"):
            render_branch("求子-待办", {})

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
