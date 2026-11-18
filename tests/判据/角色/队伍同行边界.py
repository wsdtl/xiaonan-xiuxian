"""判据 角色-157｜队伍同行边界

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


from dataclasses import replace


import uuid


import pytest


from game.core.character.contracts import CharacterCreateCommand


from game.core.database import StateMutation


from game.core.team import TeamError


from game.core.sect import SectError


COVERS = ('game/core/team/', 'game/core/sect/', 'game/core/action_group/', 'game/core/database/')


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
    asyncio.run(run())
