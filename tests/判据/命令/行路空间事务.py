"""判据 命令-103｜行路空间事务

域：行路 / 自动寻路 / 宗门空间
规则来源：行路、同行与宗门规则；自动移动独立提交，空间进入及异宗请离整笔提交。
判什么：原请求回放与变参拒绝、整队准入和位置并发、自动寻路失败重试、空间身份与位置原子提交、成员移除与驱逐。
不判什么：不涉及地图绘制、页面渲染、玩家存档或后台进程。
覆盖：见 COVERS。
反例：忙碌成员仍被移动，变目的地静默回放，入空间失败但队员已被踢，逐出失败却先移出空间。
"""
import asyncio
from dataclasses import replace
from datetime import datetime,timezone
import uuid

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateMutation
from game.core.location import LocationMoveCommand,SpaceChangeCommand
from game.core.retreat import RetreatStartCommand,RetreatError
from game.features.xinglu import TravelRequest,TravelError
from game.features.jiezhi import JiezhiError
from game.features.zongmen import SectFeatureError

COVERS = ("game/core/location/","game/core/auto_travel/","game/core/action_group/",
 "game/core/sect/","game/core/team/","game/core/exploration/","game/app.py",
 "game/features/xinglu/","game/features/biguan/","game/features/tanxian/",
 "game/features/jiezhi/","game/features/zongmen/","game/cmd/宗门/宗门事务/",
 "data/世界/内容/宗门芥子空间/", "data/玩法/行动/行路/","data/玩法/宗门/宗门事务/","文档/设计/行路.md")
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

async def _group(core,users,mode):
    if mode=='team':await _team(core,users)
    if mode=='sect':
        await _sect(core,users[0],users[1:]);await core.sect.assemble(users[0],'assemble')
        for index,user in enumerate(users[1:]):await core.sect.join_follow(user,f'follow-{index}')

async def _facts(core,users):
    return (tuple([await core.database.list_for_user(u) for u in users]),
            await core.location.current_many(users),
            await core.database.get_shared_members('宗门',users),
            await core.database.list_shared_entities('宗门'),
            await core.database.list_shared_entities('宗门同行'),
            await core.database.get_shared_members('宗门同行',users))

@pytest.mark.parametrize('mode',('personal','team','sect'))
def test_real_travel_and_original_group_replay(services,mode):
 async def run():
    core=services.core;users=await _people(core,1 if mode=='personal' else 2);a=users[0]
    await _group(core,users,mode)
    if len(users)>1:
        with pytest.raises(TravelError):await services.features.xinglu.travel(TravelRequest(users[1],'unauthorized','60 30'))
    result=await services.features.xinglu.travel(TravelRequest(a,'travel','60 30'))
    assert result.participant_user_ids==users and not result.replayed
    assert all(v.xy==(60,30) for v in await core.location.current_many(users))
    before=await _facts(core,users)
    with pytest.raises(TravelError):await services.features.xinglu.travel(TravelRequest(a,'travel','10 10'))
    assert await _facts(core,users)==before
    if mode=='team':await core.team.kick(a,users[1],'kick')
    if mode=='sect':await core.sect.kick_follow(a,users[1],'kick')
    await core.location.move(LocationMoveCommand(a,'manual',(60,30),(10,10)))
    before=await _facts(core,users)
    replay=await services.features.xinglu.travel(TravelRequest(a,'travel','60 30'))
    assert replay.replayed and replay.participant_user_ids==users
    assert replay.plan.origin.xy==(15,17) and replay.plan.destination.xy==(60,30)
    assert await _facts(core,users)==before
 asyncio.run(run())

@pytest.mark.parametrize('mode',('team','sect'))
@pytest.mark.parametrize('race',('activity','membership','position','final_write'))
def test_group_movement_checks_are_in_the_commit(services,monkeypatch,mode,race):
 async def run():
    core=services.core;users=await _people(core,2);a,b=users;await _group(core,users,mode)
    commit=core.database.commit;done=False
    async def interleave(command):
        nonlocal done
        if command.business_type=='集体行路' and not done:
            done=True
            if race=='activity':await core.retreat.start(RetreatStartCommand(b,'busy',(b,),3,NOW))
            if race=='membership':
                if mode=='team':await core.team.kick(a,b,'kick')
                else:await core.sect.kick_follow(a,b,'kick')
            if race=='position':await core.location.move(LocationMoveCommand(b,'manual',(15,17),(10,10)))
            if race=='final_write':command=replace(command,operations=(*command.operations,StateMutation(a,'failure','main',{},999)))
        return await commit(command)
    monkeypatch.setattr(core.database,'commit',interleave)
    with pytest.raises(TravelError):await services.features.xinglu.travel(TravelRequest(a,'travel','60 30'))
    assert done
    assert (await core.location.current(a)).xy==(15,17)
    assert (await core.location.current(b)).xy==((10,10) if race=='position' else (15,17))
    assert await core.database.committed_transaction(a,'travel') is None
 asyncio.run(run())

@pytest.mark.parametrize('activity',('闭关','探险'))
def test_auto_travel_failure_keeps_one_move_then_retries_activity(services,monkeypatch,activity):
 async def run():
    core=services.core;(a,)=await _people(core,1)
    await core.location.move(LocationMoveCommand(a,'far',(15,17),(10,10)))
    feature=services.features.biguan if activity=='闭关' else services.features.tanxian
    target_core=core.retreat if activity=='闭关' else core.exploration
    original=target_core.start
    async def failing(command):raise RetreatError('start failed') if activity=='闭关' else RuntimeError('start failed')
    monkeypatch.setattr(target_core,'start',failing)
    with pytest.raises(Exception,match='start failed'):await feature.start(a,'start')
    landed=await core.location.current(a)
    assert landed.xy!=(10,10)
    assert await core.database.committed_transaction(a,'start:travel') is not None
    monkeypatch.setattr(target_core,'start',original)
    started=await feature.start(a,'start')
    assert await core.location.current(a)==landed
    async def forbidden(*args,**kwargs):raise AssertionError('回放不能重新寻路')
    monkeypatch.setattr(core.auto_travel,'ensure_at_function',forbidden)
    replay=await feature.start(a,'start')
    assert replay.session_id==started.session_id and replay.replayed
 asyncio.run(run())

@pytest.mark.parametrize('same_sect_count',(1,2))
def test_mixed_sect_entry_commits_exclusion_and_positions_together(services,same_sect_count):
 async def run():
    core=services.core;users=await _people(core,3);a,b,c=users
    sect=await _sect(core,a,users[1:same_sect_count]);await _team(core,users)
    result=await services.features.jiezhi.enter(a,'enter')
    assert result.entered==users[:same_sect_count] and result.kicked==users[same_sect_count:]
    for user in result.entered:
        location=await core.location.current(user)
        assert location.space_type=='芥子空间' and location.space_id==sect.space_id and location.xy==(15,17)
    for user in result.kicked:
        assert await core.team.membership(user) is None
        location=await core.location.current(user)
        assert location.space_type=='地表' and location.xy==sect.anchor_xy
    if same_sect_count==1:assert await core.team.membership(a) is None
    else:assert (await core.team.membership(a)).team.member_user_ids==(a,b)
    await services.features.jiezhi.leave(a,'leave')
    for user in users[:same_sect_count]:assert (await core.location.current(user)).xy==(15,17)
    before=await _facts(core,users)
    replay=await services.features.jiezhi.enter(a,'enter')
    assert replay.replayed and replay.kicked==result.kicked
    assert await _facts(core,users)==before
    with pytest.raises(JiezhiError):await services.features.jiezhi.leave(a,'enter')
 asyncio.run(run())

@pytest.mark.parametrize('mode',('team','sect'))
@pytest.mark.parametrize('failure',('busy','split','membership','permission','position','final_write'))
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

@pytest.mark.parametrize('operation',('leave','kick','disband'))
@pytest.mark.parametrize('failure',(False,True))
def test_sect_membership_removal_and_space_eviction_are_atomic(services,monkeypatch,operation,failure):
 async def run():
    core=services.core;users=await _people(core,2);a,b=users;sect=await _sect(core,a,(b,))
    for user in users:await core.location.change_space(SpaceChangeCommand(user,'space',(user,),'芥子空间',sect.space_id))
    before=await _facts(core,users);commit=core.database.commit
    async def fail(command):
        if command.business_type in ('退出宗门','逐出宗门','解散宗门'):
            command=replace(command,operations=(*command.operations,StateMutation(a,'failure','main',{},999)))
        return await commit(command)
    if failure:monkeypatch.setattr(core.database,'commit',fail)
    async def act():
        if operation=='leave':await services.features.zongmen.leave(b,'remove')
        elif operation=='kick':await services.features.zongmen.kick(a,b,'remove')
        else:await services.features.zongmen.disband(a,'remove')
    if failure:
        with pytest.raises(SectFeatureError):await act()
        assert await _facts(core,users)==before
    else:
        await act()
        affected=users if operation=='disband' else (b,)
        for user in affected:
            assert await core.sect.membership(user) is None
            location=await core.location.current(user)
            assert location.space_type=='地表' and location.xy==(15,17)
 asyncio.run(run())


def test_denied_kick_does_not_evict_target_or_clear_borrowing(services):
 async def run():
    core=services.core;users=await _people(core,3);a,b,c=users;sect=await _sect(core,a,(b,c))
    await core.location.change_space(SpaceChangeCommand(c,'space',(c,),'芥子空间',sect.space_id))
    from game.core.asset import CultivationAcquisition
    from game.core.database import TransactionCommand
    plan=await core.asset.plan_cultivation_acquisitions(a,(CultivationAcquisition('功法','400101','03'),))
    await core.database.commit(TransactionCommand(a,'grant','判据准备',plan.operations,{}))
    await services.features.zongmen_cangjing.borrow(c,'borrow','400101',1)
    before=await _facts(core,users)
    with pytest.raises(SectFeatureError):await services.features.zongmen.kick(b,c,'denied')
    assert await _facts(core,users)==before
 asyncio.run(run())


@pytest.mark.parametrize('operation',('travel','space'))
def test_same_request_concurrently_commits_one_movement(services,monkeypatch,operation):
 async def run():
    core=services.core;users=await _people(core,2);a,b=users
    if operation=='space':await _sect(core,a,(b,))
    await _team(core,users)
    commit=core.database.commit;arrivals=0;barrier=asyncio.Event()
    business='集体行路' if operation=='travel' else '宗门空间:进入'
    async def synchronize(command):
        nonlocal arrivals
        if command.business_type==business and arrivals<2:
            arrivals+=1
            if arrivals==2:barrier.set()
            await barrier.wait()
        return await commit(command)
    monkeypatch.setattr(core.database,'commit',synchronize)
    before=await core.location.current_many(users)
    async def invoke():
        if operation=='travel':return await services.features.xinglu.travel(TravelRequest(a,'same','60 30'))
        return await services.features.jiezhi.enter(a,'same')
    first,second=await asyncio.gather(invoke(),invoke())
    assert arrivals==2 and (first.replayed or second.replayed)
    after=await core.location.current_many(users)
    assert all(new.version==old.version+1 for old,new in zip(before,after,strict=True))
 asyncio.run(run())


def test_raw_space_replay_does_not_move_after_exit_and_rejects_new_destination(services):
 async def run():
    core=services.core;(a,)=await _people(core,1)
    await core.location.change_space(SpaceChangeCommand(a,'enter',(a,),'芥子空间','original-space'))
    await core.location.change_space(SpaceChangeCommand(a,'leave',(a,),'地表',''))
    before=await core.location.current(a)
    replay=await core.location.change_space(SpaceChangeCommand(a,'enter',(a,),'芥子空间','original-space'))
    assert replay.replayed and await core.location.current(a)==before
    from game.core.location import LocationConflictError
    with pytest.raises(LocationConflictError):
        await core.location.change_space(SpaceChangeCommand(a,'enter',(a,),'芥子空间','other-space'))
    assert await core.location.current(a)==before
 asyncio.run(run())

@pytest.mark.parametrize('failure',('busy','final_write'))
def test_space_exit_checks_all_members_and_rolls_back(services,monkeypatch,failure):
 async def run():
    core=services.core;users=await _people(core,2);a,b=users
    await _sect(core,a,(b,));await _team(core,users)
    await services.features.jiezhi.enter(a,'enter')
    commit=core.database.commit
    if failure=='busy':await core.hosting.start(a,'host',('闭关',),now=NOW)
    async def fail(command):
        if command.business_type=='宗门空间:离开':
            command=replace(command,operations=(*command.operations,StateMutation(a,'failure','main',{},999)))
        return await commit(command)
    if failure=='final_write':monkeypatch.setattr(core.database,'commit',fail)
    before=await _facts(core,users)
    with pytest.raises(JiezhiError):await services.features.jiezhi.leave(a,'leave')
    assert await _facts(core,users)==before
 asyncio.run(run())
