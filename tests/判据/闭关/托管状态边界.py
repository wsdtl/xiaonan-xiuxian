"""判据 闭关-105｜托管状态边界

域：闭关
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


from dataclasses import replace


from datetime import datetime, timezone


import uuid


import pytest


from game.core.character.contracts import CharacterCreateCommand


from game.core.database import StateMutation, TransactionCommand


from game.core.hosting import HostingError


from game.core.player_state import StateContextUpdateCommand


COVERS = ('game/core/hosting/', 'game/core/action_group/', 'game/core/database/')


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
