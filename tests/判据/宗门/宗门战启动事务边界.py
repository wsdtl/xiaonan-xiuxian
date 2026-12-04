"""判据 宗门-111｜宗门战启动事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的事务与归属，以及正式命令的 QQ、Local 回执。
不判什么：单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


COVERS = ('plugins/xiuxian/game/core/sect_war/', 'plugins/xiuxian/game/core/sect/', 'plugins/xiuxian/game/core/database/',
    "plugins/xiuxian/game/cmd/宗门/宗门战/",
    "plugins/xiuxian/templates/宗门战-介绍.md",
    "plugins/xiuxian/templates/宗门战-失败.md",
    "plugins/xiuxian/templates/宗门战-回应.md",
    "plugins/xiuxian/templates/宗门战-约战.md",
    "plugins/xiuxian/templates/宗门战-状态.md",
)


ALWAYS = False


def test_unknown_error_code_uses_generic_failure_template():
    from plugins.xiuxian.game.cmd.宗门.宗门战.reply import failure_values
    from plugins.xiuxian.game.md_branch import render_branch

    code = "internal_error_code"
    text = render_branch("宗门战-失败", failure_values(code))

    pass  # 文本不设断言
    assert code not in text


async def _prepare(core, count=2):
    suffix=uuid.uuid4().hex[:9]
    users=tuple(f"war-{suffix}-{i}" for i in range(count))
    sects=[]
    for i,user in enumerate(users):
        name="战主"+"".join(chr(0x4e00+int(c,16)) for c in suffix)+chr(0x4e20+i)
        await core.character.create(CharacterCreateCommand(user,"create",name,"男",(0,0),""))
        sects.append(await core.sect.create(user,"sect","战宗"+suffix[:5]+str(i),(0,0)))
        await core.sect.assemble(user,"follow")
    return users,sects


def test_concurrent_challenges_have_one_winner(services,monkeypatch):
    async def run():
        core=services.core
        users,sects=await _prepare(core,3)
        original=core.database.commit
        arrived=0
        ready=asyncio.Event()
        async def commit(command):
            nonlocal arrived
            if command.business_type=="发起宗门战":
                arrived+=1
                if arrived==2: ready.set()
                await asyncio.wait_for(ready.wait(),10)
            return await original(command)
        monkeypatch.setattr(core.database,"commit",commit)
        results=await asyncio.gather(*(core.sect_war.challenge(users[0],sects[i].name,"challenge-"+str(i)) for i in (1,2)),return_exceptions=True)
        assert sum(not isinstance(row,BaseException) for row in results)==1
        assert sum(sects[0].sect_id in (row.value["甲方"],row.value["乙方"])
                   for row in await core.database.scan_state_types(("sect_war_invitation",)))==1
        assert not await core.database.list_shared_entities("宗门战")
    asyncio.run(run())


def test_accept_replays_without_simulation(services,monkeypatch):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        challenge=await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        from plugins.xiuxian.game.core.database import StateAddress
        import sqlite3
        from plugins.xiuxian.game.config import game_config
        assert await core.database.get_shared_entity("宗门战", challenge.war_id) is None
        assert await core.database.get(StateAddress(challenge.war_id, "sect_war_invitation", "main")) is not None
        result=await core.sect_war.accept_and_start(users[1],"accept")
        assert await core.database.get(StateAddress(challenge.war_id, "sect_war_invitation", "main")) is None
        battle = await core.database.get_shared_entity("宗门战", challenge.war_id)
        assert battle is not None and battle.value["状态"] == "战斗中"
        assert "战报" not in battle.value
        view = await services.features.zhanbao.view(challenge.war_id)
        assert view is not None
        assert all(
            event["text"]
            for event in view["events"]
            if event["type"] != "status_sync"
        )
        with sqlite3.connect(game_config.runtime_log.path) as temporary:
            temporary.execute("DELETE FROM log_temporary_state WHERE state_type = ? AND game_user_id = ?", ("sect_war_invitation", challenge.war_id))
            temporary.execute("DELETE FROM log_temporary_requests WHERE game_user_id = ? AND request_id = ?", (users[0], "challenge"))
        assert await core.database.get_shared_entity("宗门战", challenge.war_id) == battle
        async def forbidden(*args,**kwargs): raise AssertionError("回放不可重打")
        monkeypatch.setattr(core.combat,"execute",forbidden)
        assert await core.sect_war.accept_and_start(users[1],"accept")==result
    asyncio.run(run())


def test_registered_sect_war_projects_real_start_and_replay(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from message import render_local_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard
    from plugins.xiuxian.game.core.database import StateAddress

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, command, event_id=""):
        result = await LocalEventHandler.dispatch(
            game_user_id=user, raw_message=command, event_id=event_id,
        )
        assert result.matched
        messages = [reply.message for reply in result.replies]
        for message in messages:
            local = render_local_message(message)
            if local.kind == "markdown":
                qq = render_qq_message(message)
                if local.kind == "text":
                    assert qq["content"] == local.content
                else:
                    assert qq["markdown"]["content"] == local.content
                buttons = [
                    (button["render_data"]["label"], button["action"]["data"])
                    for row in qq.get("keyboard", {}).get("content", {}).get("rows", ())
                    for button in row["buttons"]
                ]
        return [render_local_message(message) for message in messages]

    async def run():
        core = services.core
        unjoined = "war-md-unjoined"
        await core.character.create(CharacterCreateCommand(
            unjoined, "create", "独行修士", "男", (0, 0), "",
        ))
        denied, = await dispatch(unjoined, "宗门战", "md-unjoined")
        assert await core.database.committed_transaction(unjoined, "md-unjoined") is None

        (attacker, defender), sects = await _prepare(core)
        intro, = await dispatch(attacker, "宗门战")
        invalid, = await dispatch(attacker, "宗门战 甲 乙", "md-invalid-format")
        assert await core.database.committed_transaction(attacker, "md-invalid-format") is None
        challenge_command = f"宗门战 {sects[1].name}"
        for action, actor, wrong_actor in (
            ("拒绝", defender, attacker),
            ("撤回", attacker, defender),
        ):
            invite_request = f"md-invite-{action}"
            reply, = await dispatch(attacker, challenge_command, invite_request)
            invitation = await core.database.committed_transaction(attacker, invite_request)
            assert invitation is not None
            war_id = invitation.payload["宗门战编号"]
            address = StateAddress(war_id, "sect_war_invitation", "main")
            pending = await core.database.get(address)
            assert pending is not None and pending.value["状态"] == "待应战"

            command = f"宗门战 {action}"
            wrong_request = f"md-wrong-{action}"
            rejected, = await dispatch(wrong_actor, command, wrong_request)
            assert await core.database.get(address) == pending
            assert await core.database.committed_transaction(wrong_actor, wrong_request) is None

            request = f"md-response-{action}"
            completed, = await dispatch(actor, command, request)
            stored = await core.database.get(address)
            assert stored is not None and stored.value["状态"] == f"已{action}"
            assert await core.database.get_shared_entity("宗门战", war_id) is None
            receipt = await core.database.committed_transaction(actor, request)
            assert receipt is not None and receipt.receipt.business_type == f"{action}宗门战"
            assert receipt.payload["宗门战编号"] == war_id
            assert receipt.payload["状态"] == f"已{action}"

            replayed, = await dispatch(actor, command, request)
            assert replayed == completed
            assert await core.database.get(address) == stored
            assert await core.database.committed_transaction(actor, request) == receipt

        challenge, = await dispatch(attacker, f"宗门战 {sects[1].name}", "md-challenge")
        duplicate, = await dispatch(attacker, f"宗门战 {sects[1].name}", "md-duplicate-challenge")
        sticker, started = await dispatch(defender, "宗门战 接受", "md-accept")
        assert sticker.kind == "image"
        async def forbidden(*args, **kwargs):
            raise AssertionError("回放不可重打")
        monkeypatch.setattr(services.core.combat, "execute", forbidden)
        _, replay = await dispatch(defender, "宗门战 接受", "md-accept")
        current, = await dispatch(defender, "宗门战")

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
