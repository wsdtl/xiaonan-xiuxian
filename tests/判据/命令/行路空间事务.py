"""判据 命令-103｜行路空间事务

域：命令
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


from game.core.database import StateMutation


from game.core.location import LocationMoveCommand


from game.core.retreat import RetreatStartCommand


from game.features.jiezhi import JiezhiError


COVERS = ('game/core/location/', 'game/core/team/', 'game/core/sect/', 'game/core/action_group/', 'game/core/database/', 'game/features/jiezhi/')


ALWAYS = False


NOW=datetime(2026,11,18,tzinfo=timezone.utc)


async def _people(core,count):
    suffix=uuid.uuid4().hex[:8];users=[]
    for index in range(count):
        user=f'route-{suffix}-{index}'
        name='行路'+''.join(chr(0x4e00+int(c,16)) for c in suffix)+chr(0x4e20+index)
        await core.character.create(CharacterCreateCommand(user,'create',name,'男',(15,17),''));users.append(user)
    return tuple(users)


async def _team(core,users):
    for index,user in enumerate(users[1:]):
        await core.team.invite(users[0],user,f'invite-{index}')
        await core.team.accept(user,f'accept-{index}')


async def _sect(core,leader,others=()):
    snapshot=await core.sect.create(leader,'sect',(await core.character.profile(leader)).name+'宗',(60,30))
    for index,user in enumerate(others):
        await core.sect.invite(leader,user,f'sect-invite-{index}')
        await core.sect.accept(user,f'sect-accept-{index}')
    return snapshot


async def _facts(core,users):
    return (tuple([await core.database.list_for_user(u) for u in users]),
            await core.location.current_many(users),
            await core.database.get_shared_members('宗门',users),
            await core.database.list_shared_entities('宗门'),
            await core.database.list_shared_entities('宗门同行'),
            await core.database.get_shared_members('宗门同行',users))


@pytest.mark.parametrize('mode',('team','sect'))
@pytest.mark.parametrize('failure',('final_write',))
def test_space_entry_never_partially_changes_group(services,monkeypatch,mode,failure):
 async def run():
    core=services.core;users=await _people(core,3);a,b,c=users
    await _sect(core,a,(b,))
    if mode=='team':await _team(core,users)
    else:
        await core.sect.assemble(a,'assemble');await core.sect.join_follow(b,'follow')
    if failure=='busy':await core.retreat.start(RetreatStartCommand(b,'busy',(b,),3,NOW))
    if failure=='split':await core.location.move(LocationMoveCommand(b,'split',(15,17),(10,10)))
    before=await _facts(core,users);commit=core.database.commit;intervened=False
    async def fail(command):
        nonlocal intervened,before
        if command.business_type=='宗门空间:进入' and not intervened:
            intervened=True
            if failure=='membership':
                if mode=='team':await core.team.kick(a,c,'kick')
                else:await core.sect.kick_follow(a,b,'kick')
            if failure=='permission':await core.sect.kick(a,b,'revoke')
            if failure=='position':await core.location.move(LocationMoveCommand(b,'manual',(15,17),(10,10)))
            before=await _facts(core,users)
            if failure=='final_write':command=replace(command,operations=(*command.operations,StateMutation(a,'failure','main',{},999)))
        return await commit(command)
    monkeypatch.setattr(core.database,'commit',fail)
    with pytest.raises(JiezhiError):await services.features.jiezhi.enter(a,'enter')
    assert await _facts(core,users)==before
    assert await core.database.committed_transaction(a,'enter') is None
 asyncio.run(run())
