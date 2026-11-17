"""判据 角色-157｜队伍同行边界

域：队伍 / 宗门同行 / 行为与控制占用
规则来源：队伍与同行规则；邀请无地区限制，活动或托管期间冻结成员变更。
判什么：成员身份与顺位移交、单人折叠、容量邀请、全体成员冻结、末条写入失败回滚及托管并发竞争。
不判什么：不涉及绘图、地图渲染或玩家存档。
覆盖：见 COVERS。
反例：活动中的成员被空闲队长踢出，只在入口检查状态导致托管启动与退队同时成功。
"""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import uuid

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateMutation
from game.core.action_group import ActionGroupError
from game.core.data import JsonDataError
from game.core.location import LocationMoveCommand, SpaceChangeCommand
from game.core.retreat import RetreatStartCommand
from game.core.team import TeamError
from game.core.sect import SectError
from game.core.hosting import HostingError
from game.features.duiwu import TeamFeatureError

COVERS = ("game/core/team/", "game/core/sect/", "game/core/action_group/",
          "game/features/duiwu/", "game/features/zongmen_tongxing/",
          "data/玩法/关系/队伍/", "data/玩法/宗门/宗门同行/",
          "game/core/location/", "game/cmd/关系/队伍/", "game/cmd/宗门/宗门同行/")
ALWAYS = False
NOW = datetime(2026,11,18,tzinfo=timezone.utc)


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


def test_membership_roles_capacity_and_leader_succession(services):
    async def run():
        core=services.core;users=await _people(core,4);a,b,c,d=users
        await _group(core,users,'team')
        await core.team.invite(a,c,'invite-c');await core.team.accept(c,'accept-c')
        with pytest.raises(TeamError):await core.team.invite(a,d,'full')
        with pytest.raises(ActionGroupError,match='member_cannot_start'):await core.action_group.resolve(b)
        await core.team.transfer(a,b,'transfer')
        assert (await core.team.membership(b)).team.member_user_ids==(b,a,c)
        assert (await core.team.membership(a)).role=='队员'
        await core.team.leave(b,'leave-leader')
        assert (await core.team.membership(a)).role=='队长'
        assert (await core.team.membership(a)).team.member_user_ids==(a,c)
        await core.team.leave(c,'leave-last-member')
        for user in (a,b,c):
            assert await core.team.membership(user) is None
            assert dict((await core.player_state.current(user)).states['队伍'].context)=={}
    asyncio.run(run())


def test_remote_invitation_and_acceptance_location_boundary(services):
    async def run():
        core=services.core;a,b=await _people(core,2)
        await core.location.move(LocationMoveCommand(b,'move',expected_origin_xy=(15,17),destination_xy=(60,30)))
        await services.features.duiwu.invite(a,b,'remote')
        assert (await core.team.pending_invitation(b)).inviter_user_id==a
        await services.features.duiwu.accept(b,'accept')
        assert (await core.team.membership(b)).team.member_user_ids==(a,b)
        assert (await core.location.current(b)).xy==(15,17)
        assert await core.database.committed_transaction(b,'accept') is not None
    asyncio.run(run())


def test_expired_and_former_leader_invitations_do_not_change_membership(services):
    async def run():
        core=services.core;a,b,c=await _people(core,3)
        invitation=await core.team.invite(a,b,'invite',now=NOW)
        with pytest.raises(TeamError,match='invitation_expired'):
            await core.team.accept(b,'expired',now=invitation.expires_at)
        assert await core.team.membership(b) is None
        assert await core.team.pending_invitation(b) is None
        await core.team.invite(a,b,'invite-new');await core.team.accept(b,'accept')
        await core.team.invite(a,c,'invite-c')
        await core.team.transfer(a,b,'transfer')
        with pytest.raises(TeamError,match='invitation_expired'):await core.team.accept(c,'stale-leader')
        assert await core.team.membership(c) is None
    asyncio.run(run())


@pytest.mark.parametrize('mode',('team','sect'))
@pytest.mark.parametrize('busy',('activity','hosting'))
@pytest.mark.parametrize('action',('leave','kick','disband','join','transfer'))
def test_active_or_hosted_members_freeze_entire_group(services,mode,busy,action):
    if mode=='sect' and action=='transfer':pytest.skip('宗门同行不提供领队移交')
    async def run():
        core=services.core;users=await _people(core,3);a,b,c=users
        await _group(core,users,mode)
        if mode=='team':await core.team.invite(a,c,'pending')
        if busy=='activity':await core.retreat.start(RetreatStartCommand(b,'busy',(b,),3,NOW))
        else:await core.hosting.start(a,'host',('闭关',),now=NOW)
        before=await _facts(core,users)
        error=TeamError if mode=='team' else SectError
        with pytest.raises(error):
            if mode=='team':
                if action=='leave':await core.team.leave(b,'blocked')
                elif action=='kick':await core.team.kick(a,b,'blocked')
                elif action=='disband':await core.team.disband(a,'blocked')
                elif action=='join':await core.team.accept(c,'blocked')
                else:await core.team.transfer(a,b,'blocked')
            else:
                if action=='leave':await core.sect.leave_follow(b,'blocked')
                elif action=='kick':await core.sect.kick_follow(a,b,'blocked')
                elif action=='disband':await core.sect.disband_follow(a,'blocked')
                else:await core.sect.join_follow(c,'blocked')
        assert await _facts(core,users)==before
        assert await core.database.committed_transaction(a,'blocked') is None
        if busy=='hosting':await core.hosting.cancel(a,'cancel')
        else:await core.retreat.settle(b,'finish',now=NOW+timedelta(minutes=30))
        if mode=='team':await core.team.kick(a,b,'free')
        else:await core.sect.kick_follow(a,b,'free')
    asyncio.run(run())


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


@pytest.mark.parametrize('mode',('team','sect'))
@pytest.mark.parametrize('winner',('hosting','membership'))
def test_hosting_and_membership_change_cannot_commit_together(services,monkeypatch,mode,winner):
    async def run():
        core=services.core;users=await _people(core,2);a,b=users;await _group(core,users,mode)
        commit=core.database.commit;intervened=False
        async def kick():
            if mode=='team':await core.team.kick(a,b,'kick')
            else:await core.sect.kick_follow(a,b,'kick')
        async def interleave(command):
            nonlocal intervened
            target=('请离队伍成员' if mode=='team' else '请离宗门同行') if winner=='hosting' else '托管:启动'
            if not intervened and command.business_type==target:
                intervened=True
                if winner=='hosting':await core.hosting.start(a,'host',('闭关',),now=NOW)
                else:await kick()
            return await commit(command)
        monkeypatch.setattr(core.database,'commit',interleave)
        if winner=='hosting':
            with pytest.raises(TeamError if mode=='team' else SectError):await kick()
            assert (await core.hosting.current(a)).participant_user_ids==users
            assert (await core.action_group.group_for_user(a)).participant_user_ids==users
        else:
            with pytest.raises(HostingError):await core.hosting.start(a,'host',('闭关',),now=NOW)
            assert await core.hosting.current(a) is None
            assert await core.database.committed_transaction(a,'host') is None
        assert intervened
    asyncio.run(run())


@pytest.mark.parametrize('failure',('route','space','leader_moved','final_write'))
def test_remote_acceptance_is_reachable_and_atomic(services,monkeypatch,failure):
    async def run():
        core=services.core;a,b=await _people(core,2)
        await core.location.move(LocationMoveCommand(b,'far',(15,17),(60,30)))
        await services.features.duiwu.invite(a,b,'invite')
        if failure=='space':
            await core.location.change_space(SpaceChangeCommand(a,'space',(a,),'芥子空间','test-space'))
        if failure=='route':
            def blocked(query):raise JsonDataError('正式路网不可达')
            monkeypatch.setattr(core.world,'plan_journey',blocked)
        before=await _facts(core,(a,b));origin=await core.location.current(b)
        commit=core.database.commit;intervened=False
        async def failing(command):
            nonlocal intervened
            if command.business_type=='接受队伍邀请':
                if failure=='leader_moved' and not intervened:
                    intervened=True
                    await core.location.move(LocationMoveCommand(a,'moved',(15,17),(60,30)))
                if failure=='final_write':
                    command=replace(command,operations=(*command.operations,StateMutation(b,'failure','main',{},999)))
            return await commit(command)
        monkeypatch.setattr(core.database,'commit',failing)
        with pytest.raises(TeamFeatureError):await services.features.duiwu.accept(b,'accept')
        assert await _facts(core,(a,b))==before
        assert await core.location.current(b)==origin
        assert await core.team.membership(b) is None
        assert await core.database.committed_transaction(b,'accept') is None
    asyncio.run(run())


@pytest.mark.parametrize('busy',('activity','hosting'))
def test_view_and_reject_remain_available_while_membership_is_frozen(services,busy):
    async def run():
        core=services.core;a,b=await _people(core,2)
        await services.features.duiwu.invite(a,b,'invite')
        if busy=='activity':await core.retreat.start(RetreatStartCommand(b,'busy',(b,),3,NOW))
        else:await core.hosting.start(b,'host',('闭关',),now=NOW)
        assert (await core.player_state.authorize(b,'空闲或活动中')).allowed
        assert (await services.features.duiwu.page(b)).invitation is not None
        await services.features.duiwu.reject(b,'reject')
        assert await core.team.pending_invitation(b) is None
    asyncio.run(run())
