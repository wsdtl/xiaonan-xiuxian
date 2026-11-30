"""判据 角色-157｜队伍同行边界

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重、归属底线及宗门同行命令的两端回包投影。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


from dataclasses import replace


import uuid


import pytest


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import StateMutation


from plugins.xiuxian.game.core.team import TeamError


from plugins.xiuxian.game.core.sect import SectError
from plugins.xiuxian.game.features.caiyao import HerbGatheringFeatureError




ALWAYS = False


async def _people(core,count):
    suffix=uuid.uuid4().hex[:8];users=[]
    for index in range(count):
        user=f'membership-{suffix}-{index}'
        name='结伴'+''.join(chr(ord('甲')+int(c,16)) for c in suffix)+chr(ord('甲')+index)
        await core.character.create(CharacterCreateCommand(user,'create',name,'男',(15,17),''))
        users.append(user)
    return tuple(users)


async def _group(core,users,mode):
    if mode=='team':
        await core.team.invite(users[0],users[1],'invite')
        await core.team.accept(users[1],'accept')
    else:
        await core.sect.create(users[0],'sect',(await core.character.profile(users[0])).name+'宗',(15,17))
        for index,user in enumerate(users[1:]):
            await core.sect.invite(users[0],user,f'sect-invite-{index}')
            await core.sect.accept(user,f'sect-accept-{index}')
        await core.sect.assemble(users[0],'assemble')
        await core.sect.join_follow(users[1],'join')


def test_sect_follow_command_projects_actions_and_operations(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from launch.message_events import snapshot_from_message
    from message import render_local_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_services", services)

    async def render(user, request, argument, exits, *, member_ids=()):
        command = f"宗门同行 {argument}" if argument else "宗门同行"
        result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=request)
        assert result.matched
        (reply,) = result.replies
        payload = reply.message
        local = render_local_message(payload)
        qq = render_qq_message(payload)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        if member_ids:
            links = snapshot_from_message(payload).interactions
            assert {link.data for link in links if link.kind == "command_link"} == {
                f"查看 {member_id}" for member_id in member_ids
            }
        return local.content

    async def run():
        leader, member, outsider = await _people(services.core, 3)
        await _group(services.core, (leader, member), "sect")
        actions = ["宗门同行", "人物"]
        help_actions = ["帮助 宗门同行", "人物"]
        page = await render(leader, "page", "", ["宗门同行 解散"], member_ids=(leader, member))
        pass  # 文本不设断言
        await render(member, "format", "请离", help_actions)
        await render(outsider, "unknown", "", help_actions)
        await render(member, "leave", "离开", actions)
        await render(member, "can-join", "", ["宗门同行 加入"])
        await render(member, "rejoin", "加入", actions)
        await render(leader, "end", "解散", actions)
        await render("uncreated-sect-follow", "guard", "", [])

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()


async def _facts(core,users):
    return (tuple([await core.database.list_for_user(u) for u in users]),
            await core.database.list_shared_entities('宗门同行'),
            await core.database.get_shared_members('宗门同行',users))


@pytest.mark.parametrize('mode',('team','sect'))
def test_membership_transaction_final_write_failure_rolls_back(services,monkeypatch,mode):
    async def run():
        core=services.core;users=await _people(core,2);a,b=users;await _group(core,users,mode)
        before=await _facts(core,users);commit=core.database.commit
        async def failing(command):
            if command.business_type in ('请离队伍成员','请离宗门同行'):
                command=replace(command,operations=(*command.operations,StateMutation(a,'failure','main',{},999)))
            return await commit(command)
        monkeypatch.setattr(core.database,'commit',failing)
        with pytest.raises(TeamError if mode=='team' else SectError):
            if mode=='team':await core.team.kick(a,b,'kick')
            else:await core.sect.kick_follow(a,b,'kick')
        assert await _facts(core,users)==before
        assert await core.database.committed_transaction(a,'kick') is None
        monkeypatch.setattr(core.database,'commit',commit)
        if mode=='team':await core.team.kick(a,b,'kick')
        else:await core.sect.kick_follow(a,b,'kick')
        if mode=='sect':
            await core.sect.join_follow(b, 'join-again')
            after_leave = None
            async def leave_before_start(command):
                nonlocal after_leave
                if command.business_type == '采药开始':
                    await core.sect.leave_follow(b, 'concurrent-leave')
                    after_leave = await _facts(core, users)
                return await commit(command)
            monkeypatch.setattr(core.database, 'commit', leave_before_start)
            with pytest.raises(HerbGatheringFeatureError):
                await services.features.caiyao.start(a, 'start')
            assert after_leave is not None
            assert await _facts(core, users) == after_leave
            assert await core.database.committed_transaction(a, 'start') is None
    asyncio.run(run())


def test_temporary_invitation_rolls_back_and_cleanup_preserves_membership(services, monkeypatch):
    """跨库存储只保留必要正式事实；末条失败不留下半份邀请。"""
    import json
    import sqlite3
    from plugins.xiuxian.game.config import game_config
    from plugins.xiuxian.game.core.database import StateAddress

    async def run():
        core = services.core
        a, b = await _people(core, 2)
        before = await _facts(core, (a, b))
        commit = core.database.commit

        async def fail(command):
            if command.business_type == "队伍邀请":
                command = replace(command, operations=(*command.operations,
                    StateMutation(a, "failure", "main", {}, 999)))
            return await commit(command)

        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(TeamError):
            await core.team.invite(a, b, "temporary-invite")
        assert await _facts(core, (a, b)) == before
        assert await core.database.committed_transaction(a, "temporary-invite") is None
        monkeypatch.setattr(core.database, "commit", commit)
        await core.team.invite(a, b, "temporary-invite")
        assert await core.team.committed_operation(a, "temporary-invite", "队伍邀请", {"目标": b})
        with sqlite3.connect(core.database.path) as database:
            stored = database.execute("SELECT state_json FROM player_state WHERE game_user_id = ?", (b,)).fetchone()
            assert "team_invite/main" not in json.loads(stored[0])
            assert database.execute("SELECT 1 FROM committed_requests WHERE game_user_id = ? AND request_id = ?",
                                    (a, "temporary-invite")).fetchone() is None
        with sqlite3.connect(game_config.runtime_log.path) as database:
            assert database.execute("SELECT 1 FROM log_temporary_state WHERE game_user_id = ? AND state_type = 'team_invite'", (b,)).fetchone()
            assert database.execute("SELECT 1 FROM log_temporary_requests WHERE game_user_id = ? AND request_id = ?", (a, "temporary-invite")).fetchone()
        await core.team.accept(b, "formal-accept")
        membership = await core.team.membership(b)
        assert membership is not None
        accepted = await core.database.committed_transaction(b, "formal-accept")
        assert accepted is not None
        with sqlite3.connect(game_config.runtime_log.path) as database:
            database.execute("DELETE FROM log_temporary_state WHERE game_user_id IN (?, ?)", (a, b))
            database.execute("DELETE FROM log_temporary_requests WHERE game_user_id IN (?, ?)", (a, b))
        assert await core.database.get(StateAddress(b, "team_invite", "main")) is None
        assert await core.database.committed_transaction(a, "temporary-invite") is None
        assert await core.team.membership(b) == membership
        assert await core.database.committed_transaction(b, "formal-accept") == accepted
        from datetime import datetime, timezone
        with sqlite3.connect(game_config.runtime_log.path) as database:
            database.execute("INSERT INTO log_temporary_state VALUES (?, ?, 'main', '{}', 1, ?)",
                             (a, "team_invite", "2000-01-01T00:00:00+00:00"))
            database.execute("INSERT INTO log_temporary_state VALUES (?, ?, 'main', '{}', 1, ?)",
                             (b, "birth_request", datetime.now(timezone.utc).isoformat()))
        report = await services.features.maintenance.run_due()
        assert report.temporary_records >= 1
        assert await core.database.get(StateAddress(a, "team_invite", "main")) is None
        assert await core.database.get(StateAddress(b, "birth_request", "main")) is not None
        assert await core.team.membership(b) == membership
        assert await core.database.committed_transaction(b, "formal-accept") == accepted
    asyncio.run(run())


def test_sect_identity_admission_is_checked_at_commit_and_replay_survives_activity(services, monkeypatch):
    from plugins.xiuxian.game.core.player_state import StateTransitionCommand
    from plugins.xiuxian.game.core.database import TransactionCommand

    async def run():
        core = services.core
        (actor,) = await _people(core, 1)
        name = (await core.character.profile(actor)).name + "宗"
        commit = core.database.commit
        async def race(command):
            if command.business_type == "创建宗门":
                plan = await core.player_state.plan_transition(StateTransitionCommand(
                    actor, "busy", "行为", "520003", {"闭关编号": "audit"}))
                await commit(TransactionCommand(actor, "busy", "判据准备", (plan.mutation,), {}))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", race)
        with pytest.raises(SectError):
            await core.sect.create(actor, "sect", name, (15, 17))
        assert await core.sect.membership(actor) is None
        assert await core.database.committed_transaction(actor, "sect") is None
        monkeypatch.setattr(core.database, "commit", commit)
        await core.player_state.finish_behavior(actor, "finish")
        original = await core.sect.create(actor, "sect", name, (15, 17))
        await core.player_state.transition(StateTransitionCommand(
            actor, "later", "行为", "520003", {"闭关编号": "later"}))
        assert await core.sect.create(actor, "sect", name, (15, 17)) == original
        with pytest.raises(SectError):
            await core.sect.create(actor, "sect", name + "甲", (15, 17))
        await core.player_state.finish_behavior(actor, "finish-later")
        successor, target = await _people(core, 2)
        for index, user in enumerate((successor, target)):
            await core.sect.invite(actor, user, "invite-" + str(index))
            await core.sect.accept(user, "accept")
        async def lose_authority(command):
            if command.business_type == "任命长老":
                await core.sect.transfer(actor, successor, "transfer-first")
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", lose_authority)
        with pytest.raises(SectError):
            await core.sect.appoint_elder(actor, target, "appoint")
        assert (await core.sect.membership(target)).role == "弟子"
        assert await core.database.committed_transaction(actor, "appoint") is None
        async def target_starts_activity(command):
            if command.business_type == "解散宗门":
                plan = await core.player_state.plan_transition(StateTransitionCommand(
                    target, "target-busy", "行为", "520003", {"闭关编号": "audit"}))
                await commit(TransactionCommand(target, "target-busy", "判据准备", (plan.mutation,), {}))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", target_starts_activity)
        members = await core.sect.members(original.sect_id)
        with pytest.raises(SectError):
            await core.sect.disband(successor, "disband")
        assert await core.sect.members(original.sect_id) == members
        assert await core.sect.sect(original.sect_id) is not None
        assert await core.database.committed_transaction(successor, "disband") is None
        monkeypatch.setattr(core.database, "commit", commit)
        await core.player_state.finish_behavior(target, "finish-target")
        feature = services.features.zongmen_tongxing
        await feature.assemble(successor, "follow-assemble")
        await feature.join(target, "follow-join")
        await feature.leave(target, "follow-leave")
        await core.sect.leave(target, "leave-sect")
        await core.sect.disband(successor, "disband-final")
        before = await _facts(core, (actor, successor, target))
        from plugins.xiuxian.game.cmd.宗门.宗门同行.md_reply import operation_values
        from plugins.xiuxian.game.features.zongmen_tongxing import SectFollowFeatureError
        from plugins.xiuxian.game.md_branch import render_branch
        for user, action, request in ((successor, "assemble", "follow-assemble"),
                                       (target, "join", "follow-join"),
                                       (target, "leave", "follow-leave")):
            result = await getattr(feature, action)(user, request)
            assert result.page is None
            pass  # 文本不设断言
        with pytest.raises(SectFollowFeatureError):
            await feature.join(target, "follow-leave")
        with pytest.raises(SectFollowFeatureError):
            await feature.join(target, "new-join")
        assert await _facts(core, (actor, successor, target)) == before
    asyncio.run(run())
