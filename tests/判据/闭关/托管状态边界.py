"""判据 闭关-105｜托管状态边界

域：托管 / 行动组 / 状态占用
规则来源：托管规则；计划固定同行身份，单步请求持久化，取消只释放本计划控制。
判什么：单人、队伍、宗门托管；真实闭关循环；回放变参、并发、重启、暂停恢复、取消回滚和旧执行隔离。
不判什么：不启动调度器或后台，不判游戏概率与数值平衡。
覆盖：见 COVERS。
反例：托管启动字段报错，旧执行验证新活动，同执行号第二次暂停不能保存，取消释放其他计划。
"""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateMutation, TransactionCommand, StateConflictError
from game.core.hosting import HostingError, HostingService
from game.core.player_state import StateContextUpdateCommand
from game.core.retreat import RetreatStartCommand

COVERS = ("game/core/hosting/", "game/core/action_group/", "game/features/tuoguan/",
          "game/cmd/行动/托管/", "data/玩法/行动/托管/", "game/cmd/access_guard.py")
ALWAYS = False
NOW = datetime(2026, 11, 18, tzinfo=timezone.utc)


async def _people(core, count):
    suffix=uuid.uuid4().hex[:8]
    users=[]
    for index in range(count):
        user=f'hosting-{suffix}-{index}'
        name='托管'+''.join(chr(ord('甲')+int(c,16)) for c in suffix)+chr(ord('甲')+index)
        await core.character.create(CharacterCreateCommand(user,'create',name,'男',(15,17),''))
        users.append(user)
    return tuple(users)


async def _team(core, users):
    for index,user in enumerate(users[1:]):
        await core.team.invite(users[0],user,f'invite-{index}')
        await core.team.accept(user,f'accept-{index}')


async def _snapshot(core, users, session_id):
    return (tuple([await core.database.list_for_user(u) for u in users]),
            await core.database.get_shared_entity('托管计划',session_id))


@pytest.mark.parametrize('mode',('personal','team','sect'))
def test_hosting_initializes_real_action_groups(services,mode):
    async def run():
        core=services.core;users=await _people(core,1 if mode=='personal' else 2)
        if mode=='team':await _team(core,users)
        if mode=='sect':
            await core.sect.create(users[0],'sect',(await core.character.profile(users[0])).name+'宗',(15,17))
            await core.sect.invite(users[0],users[1],'sect-invite')
            await core.sect.accept(users[1],'sect-accept')
            await core.sect.assemble(users[0],'follow')
            await core.sect.join_follow(users[1],'join')
        session=await core.hosting.start(users[0],'host',('闭关','采矿','闭关'),now=NOW)
        assert (session.mode,session.participant_user_ids)==(mode,users)
        group=await core.action_group.group_for_user(users[0])
        assert session.action_group_id==group.action_group_id
        for user in users:
            state=await core.player_state.current(user)
            assert state.states['控制'].context['托管编号']==session.session_id
        if len(users)>1:
            for method in (core.hosting.cancel,core.hosting.resume):
                with pytest.raises(HostingError):await method(users[1],'unauthorized-'+method.__name__)
        cancelled=await core.hosting.cancel(users[0],'cancel')
        assert cancelled.status=='已取消'
        assert all([(await core.hosting.current(u)) is None for u in users])
    asyncio.run(run())


def test_hosting_replay_and_concurrent_start_bind_original_sequence(services,monkeypatch):
    async def run():
        core=services.core;(user,)=await _people(core,1)
        original=core.database.committed_transaction;barrier=asyncio.Event();arrivals=0
        async def synchronized(owner,request):
            nonlocal arrivals
            result=await original(owner,request)
            if owner==user and request=='host' and result is None:
                arrivals+=1
                if arrivals==2:barrier.set()
                await barrier.wait()
            return result
        monkeypatch.setattr(core.database,'committed_transaction',synchronized)
        transition=core.player_state.plan_transition
        async def checked_transition(command, *, snapshot=None):
            if command.state_type=='控制' and command.target_state_id=='520009':
                assert snapshot is not None, '启动必须复用本轮已核验的状态快照'
            return await transition(command,snapshot=snapshot)
        monkeypatch.setattr(core.player_state,'plan_transition',checked_transition)
        first,second=await asyncio.gather(*[core.hosting.start(user,'host',('闭关',),now=NOW) for _ in range(2)])
        assert first==second
        before=await _snapshot(core,(user,),first.session_id)
        with pytest.raises(HostingError,match='request_conflict'):
            await core.hosting.start(user,'host',('采矿',),now=NOW)
        assert await _snapshot(core,(user,),first.session_id)==before
        await core.hosting.cancel(user,'cancel')
        assert await core.hosting.start(user,'host',('闭关',),now=NOW)==first
        fresh=await core.hosting.start(user,'fresh',('采药',),now=NOW)
        await core.hosting.cancel(user,'cancel')
        assert (await core.hosting.current(user)).session_id==fresh.session_id
    asyncio.run(run())


def test_real_retreat_execution_restart_and_expiry_counts_completed_cycle(services):
    async def run():
        core=services.core;users=await _people(core,2);await _team(core,users)
        host=await core.hosting.start(users[0],'host',('闭关',),now=NOW)
        start=await core.hosting.claim_execution(host.session_id,now=NOW)
        reboot=HostingService(core.data,core.database,core.player_state,core.action_group);reboot.initialize()
        recovered=await reboot.claim_execution(host.session_id,now=NOW+timedelta(seconds=1))
        assert recovered.request_id==start.request_id
        assert not await reboot.verify_execution(start)
        assert await reboot.authorize_execution(game_user_id=users[0],request_id=start.request_id,activity='闭关',phase='start')
        await core.retreat.start(RetreatStartCommand(users[0],start.request_id,users,3,NOW))
        assert await reboot.verify_execution(start)
        waiting=await reboot.complete_execution(start,success=True,now=NOW)
        assert waiting.phase=='待结束'
        assert (await reboot.complete_execution(start,success=True,now=NOW))==waiting
        assert await reboot.claim_execution(host.session_id,now=NOW+timedelta(seconds=1799)) is None
        end=await reboot.claim_execution(host.session_id,now=NOW+timedelta(days=1))
        await core.retreat.settle(users[0],end.request_id,now=NOW+timedelta(days=1))
        assert await reboot.verify_execution(end)
        finished=await reboot.complete_execution(end,success=True,now=NOW+timedelta(days=1))
        assert finished.status=='已到期' and finished.cycle_count==1
        for user in users:
            assert (await reboot.latest(user))==finished
            assert (await core.player_state.current(user)).states['控制'].state_id=='520008'
    asyncio.run(run())


def test_pause_can_recur_without_execution_count_change(services,monkeypatch):
    async def run():
        core=services.core;users=await _people(core,2);await _team(core,users)
        session=await core.hosting.start(users[0],'host',('闭关',),now=NOW)
        original=core.action_group.group_for_user;valid=True
        async def group(user):
            value=await original(user)
            return value if valid else replace(value,action_group_id='different-group')
        monkeypatch.setattr(core.action_group,'group_for_user',group)
        for index in range(2):
            valid=False
            assert await core.hosting.claim_execution(session.session_id,now=NOW) is None
            paused=await core.hosting.current(users[0])
            assert paused.status=='已暂停' and paused.execution_count==0
            valid=True
            await core.hosting.resume(users[0],f'resume-{index}',now=NOW)
    asyncio.run(run())


@pytest.mark.parametrize('field,value',(('leader_user_id','other'),('participant_user_ids',('other',)),
    ('activity','采矿'),('phase','执行结束'),('command','采矿'),('request_id','other')))
def test_execution_identity_cannot_be_reused_or_rewritten(services,field,value):
    async def run():
        core=services.core;(user,)=await _people(core,1)
        session=await core.hosting.start(user,'host',('闭关',),now=NOW)
        execution=await core.hosting.claim_execution(session.session_id,now=NOW)
        altered=replace(execution,**{field:value})
        before=await _snapshot(core,(user,),session.session_id)
        assert not await core.hosting.verify_execution(altered)
        await core.hosting.complete_execution(altered,success=True,now=NOW)
        assert await _snapshot(core,(user,),session.session_id)==before
        await core.hosting.cancel(user,'cancel')
        await core.retreat.start(RetreatStartCommand(user,'manual',(user,),3,NOW))
        assert not await core.hosting.verify_execution(execution)
    asyncio.run(run())


@pytest.mark.parametrize('phase',('start','cancel'))
def test_hosting_transaction_failure_rolls_back_all_controls(services,monkeypatch,phase):
    async def run():
        core=services.core;users=await _people(core,2);await _team(core,users)
        existing=await core.hosting.start(users[0],'host',('闭关',),now=NOW) if phase=='cancel' else None
        before=tuple([await core.database.list_for_user(u) for u in users])
        before_shared=await core.database.list_shared_entities('托管计划')
        commit=core.database.commit;attempts=0
        async def failing(command):
            nonlocal attempts
            if command.business_type==('托管:启动' if phase=='start' else '托管:取消'):
                attempts+=1
                command=replace(command,operations=(*command.operations,StateMutation(users[0],'conflict','main',{},999)))
            return await commit(command)
        monkeypatch.setattr(core.database,'commit',failing)
        with pytest.raises(HostingError):
            if phase=='start':await core.hosting.start(users[0],'host',('闭关',),now=NOW)
            else:await core.hosting.cancel(users[0],'cancel')
        assert tuple([await core.database.list_for_user(u) for u in users])==before
        assert await core.database.list_shared_entities('托管计划')==before_shared
        assert await core.database.committed_transaction(users[0],'host' if phase=='start' else 'cancel') is None
        monkeypatch.setattr(core.database,'commit',commit)
        if phase=='start':await core.hosting.start(users[0],'host',('闭关',),now=NOW)
        else:await core.hosting.cancel(users[0],'cancel')
        assert attempts==(1 if phase=='start' else 3)
    asyncio.run(run())


def test_cancel_never_releases_another_plan_control(services):
    async def run():
        core=services.core;users=await _people(core,2);await _team(core,users)
        session=await core.hosting.start(users[0],'host',('闭关',),now=NOW)
        state=await core.player_state.current(users[1])
        context=dict(state.states['控制'].context);context['托管编号']='new-plan'
        plan=await core.player_state.plan_context_update(StateContextUpdateCommand(users[1],'控制',context,'520009'))
        await core.database.commit(TransactionCommand(users[1],'replace','判据准备',(plan.mutation,),{}))
        before=await _snapshot(core,users,session.session_id)
        with pytest.raises(HostingError,match='session_invalid'):await core.hosting.cancel(users[0],'cancel')
        assert await _snapshot(core,users,session.session_id)==before
        assert not await core.hosting.authorize_execution(game_user_id=users[0],request_id='stale',activity='闭关',phase='start')
    asyncio.run(run())


def test_concurrent_resume_replays_original_result(services,monkeypatch):
    async def run():
        core=services.core;(user,)=await _people(core,1)
        session=await core.hosting.start(user,'host',('闭关',),now=NOW)
        execution=await core.hosting.claim_execution(session.session_id,now=NOW)
        await core.hosting.complete_execution(execution,success=False,now=NOW)
        original=core.database.committed_transaction;arrivals=0;barrier=asyncio.Event()
        async def synchronized(owner,request):
            nonlocal arrivals
            result=await original(owner,request)
            if request=='resume' and result is None:
                arrivals+=1
                if arrivals==2:barrier.set()
                await barrier.wait()
            return result
        monkeypatch.setattr(core.database,'committed_transaction',synchronized)
        first,second=await asyncio.gather(
            core.hosting.resume(user,'resume',now=NOW),
            core.hosting.resume(user,'resume',now=NOW+timedelta(seconds=1)))
        assert first==second
        assert first.status=='运行中'
        assert await core.hosting.resume(user,'resume',now=NOW+timedelta(seconds=2))==first
    asyncio.run(run())


@pytest.mark.parametrize('operation',('claim','complete','cancel'))
def test_same_hosting_step_concurrency_never_double_advances(services,monkeypatch,operation):
    async def run():
        core=services.core;(user,)=await _people(core,1)
        session=await core.hosting.start(user,'host',('闭关',),now=NOW)
        execution=None
        if operation=='complete':
            execution=await core.hosting.claim_execution(session.session_id,now=NOW)
        commit=core.database.commit;arrivals=0;barrier=asyncio.Event()
        business={'claim':'托管:认领步骤','complete':'托管:完成步骤','cancel':'托管:取消'}[operation]
        async def synchronized(command):
            nonlocal arrivals
            if command.business_type==business and arrivals<2:
                arrivals+=1
                if arrivals==2:barrier.set()
                await barrier.wait()
            return await commit(command)
        monkeypatch.setattr(core.database,'commit',synchronized)
        async def invoke(index):
            when=NOW+timedelta(seconds=index)
            if operation=='claim':return await core.hosting.claim_execution(session.session_id,now=when)
            if operation=='complete':return await core.hosting.complete_execution(execution,success=True,now=when)
            return await core.hosting.cancel(user,'cancel')
        results=await asyncio.gather(invoke(0),invoke(1))
        assert arrivals==2
        current=await core.hosting.current(user)
        if operation=='cancel':
            assert current is None and all(r.status=='已取消' for r in results)
        else:
            assert current.execution_count==1
            assert current.phase==('执行开始' if operation=='claim' else '待结束')
            assert current.cycle_count==0
    asyncio.run(run())
