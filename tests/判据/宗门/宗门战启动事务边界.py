"""判据 宗门-111｜宗门战启动事务边界

域：宗门 / 宗门战
规则来源：双方宗主约战应战，接受即锁定同行，个人待战阵法与参战启动同事务。
判什么：请求事实回放、变参拒绝、并发约战唯一性、名单构筑竞争和过期。
不判什么：不重复战果数值；不读取玩家存档和美术。
覆盖：见 COVERS。
反例：同宗同时两战；旧请求重复模拟；名单变化仍按旧快照扣槽。
"""
import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest
import game.core.sect_war.service as war_module
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand, StateMutation, StateAddress, StateConflictError
from game.core.sect_war import SectWarError

COVERS = ("game/core/sect_war/", "game/features/zongmen_zhan/", "game/cmd/宗门/宗门战/", "data/玩法/宗门/宗门战/")
ALWAYS = False


@pytest.mark.parametrize("action", ("reject","withdraw"))
@pytest.mark.parametrize("hosted", (False,True))
def test_terminal_without_follow_still_requires_autonomy(services,action,hosted):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        actor=users[1] if action=="reject" else users[0]
        await core.sect.disband_follow(actor,"disband-follow")
        if hosted:
            await core.hosting.start(actor,"hosting",("闭关",),now=datetime.now(timezone.utc))
            with pytest.raises(SectWarError,match="actor_busy"):
                await getattr(core.sect_war,action)(actor,"terminal")
        else:
            result=await getattr(core.sect_war,action)(actor,"terminal")
            assert result.status==("已拒绝" if action=="reject" else "已撤回")
            assert await getattr(core.sect_war,action)(actor,"terminal")==result
    asyncio.run(run())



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


def test_challenge_replays_original_view(services):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        result=await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        assert await core.sect_war.challenge(users[0],sects[1].name,"challenge")==result
        with pytest.raises(SectWarError):
            await core.sect_war.challenge(users[0],sects[0].name,"challenge")
    asyncio.run(run())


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
                   for row in await core.database.list_shared_entities("宗门战"))==1
    asyncio.run(run())


def test_accept_replays_without_simulation(services,monkeypatch):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        result=await core.sect_war.accept_and_start(users[1],"accept")
        async def forbidden(*args,**kwargs): raise AssertionError("回放不可重打")
        monkeypatch.setattr(core.combat,"execute",forbidden)
        assert await core.sect_war.accept_and_start(users[1],"accept")==result
    asyncio.run(run())


@pytest.mark.parametrize("side", (0,1))
@pytest.mark.parametrize("race", ("hosting","follow","sect","location","character","weapon","cultivation","inventory","formation","companion"))
def test_accept_rejects_changed_facts_without_consuming(services,monkeypatch,side,race):
    async def run():
        from game.core.database import SharedEntityMutation, LocationMutation
        from game.core.asset import InventoryAdjustment
        from game.core.medicine import PreparedBattleMedicine
        core=services.core
        users,sects=await _prepare(core)
        for user in users:
            reserve=await core.asset.plan_formation_reserve_acquisition(user,"530010","01")
            await core.database.commit(TransactionCommand(user,"reserve","判据准备",(reserve.operation,),{}))
            await core.formation.arm(user,"arm",reserve.stack.state_key)
            pill=await core.character.plan_battle_medicine(user,medicine=PreparedBattleMedicine("120023","01"))
            await core.database.commit(TransactionCommand(user,"pill","判据准备",(pill.operation,),{}))
        challenge=await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        original=core.combat.execute
        changed=None
        async def execute(*args,**kwargs):
            nonlocal changed
            result=await original(*args,**kwargs)
            user=users[side]
            if race=="hosting":
                await core.hosting.start(user,"hosting",("闭关",),now=datetime.now(timezone.utc))
            elif race=="follow":
                await core.sect.disband_follow(user,"disband")
            elif race=="sect":
                await core.sect.disband(user,"disband")
            elif race=="location":
                location=await core.location.current(user)
                await core.database.commit(TransactionCommand(user,"change","判据准备",(LocationMutation(user,(1,0),location.version),),{}))
            elif race=="inventory":
                plan=await core.asset.plan_inventory_changes(user,(InventoryAdjustment("100001","01",2),))
                await core.database.commit(TransactionCommand(user,"change","判据准备",plan.operations,{}))
            elif race=="companion":
                # 预检无同行道侣，模拟并发入槽；本次必须拒绝，不能静默漏算。
                await core.database.commit(TransactionCommand(user,"change","判据准备",(StateMutation(user,"companion_active","main",{"道侣编号":"200001"},0),),{}))
            else:
                kind="prepared_formation" if race=="formation" else race
                row=await core.database.get(StateAddress(user,kind,"main"))
                await core.database.commit(TransactionCommand(user,"change","判据准备",(StateMutation(user,kind,"main",row.value,row.version),),{}))
            changed=tuple([await core.database.list_for_user(u) for u in users])
            return result
        monkeypatch.setattr(core.combat,"execute",execute)
        with pytest.raises((StateConflictError,SectWarError)):
            await core.sect_war.accept_and_start(users[1],"accept")
        assert tuple([await core.database.list_for_user(u) for u in users])==changed
        assert (await core.database.get_shared_entity("宗门战",challenge.war_id)).value["状态"]=="待应战"
        assert await core.database.committed_transaction(users[1],"accept") is None
        for user in users:
            assert await core.formation.prepared(user) is not None
            assert (await core.character.profile(user)).prepared_battle_medicine is not None
    asyncio.run(run())


def test_accept_cannot_cross_expiry(services,monkeypatch):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        challenge=await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        before=tuple([await core.database.list_for_user(u) for u in users])
        record=await core.database.get_shared_entity("宗门战",challenge.war_id)
        deadline=datetime.fromisoformat(record.value["过期时间"])
        original=core.combat.execute
        async def execute(*args,**kwargs):
            result=await original(*args,**kwargs)
            monkeypatch.setattr(war_module,"_now",lambda:deadline)
            return result
        monkeypatch.setattr(core.combat,"execute",execute)
        with pytest.raises(SectWarError,match="cannot_accept"):
            await core.sect_war.accept_and_start(users[1],"accept")
        assert tuple([await core.database.list_for_user(u) for u in users])==before
        current=await core.sect_war.challenge(users[0],sects[1].name,"new-challenge")
        assert current.war_id!=challenge.war_id
        assert (await core.database.get_shared_entity("宗门战",challenge.war_id)).value["状态"]=="已过期"
    asyncio.run(run())


@pytest.mark.parametrize("same_request", (False,True))
def test_concurrent_accepts_start_once(services,monkeypatch,same_request):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        challenge=await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        original=core.database.commit
        arrived=0
        ready=asyncio.Event()
        async def commit(command):
            nonlocal arrived
            if command.business_type=="接受并开始宗门战":
                arrived+=1
                if arrived==2: ready.set()
                await asyncio.wait_for(ready.wait(),10)
            return await original(command)
        monkeypatch.setattr(core.database,"commit",commit)
        requests=("accept","accept" if same_request else "accept-2")
        results=await asyncio.gather(*(core.sect_war.accept_and_start(users[1],request) for request in requests),return_exceptions=True)
        assert sum(not isinstance(row,BaseException) for row in results)==(2 if same_request else 1)
        if same_request: assert results[0]==results[1]
        record=await core.database.get_shared_entity("宗门战",challenge.war_id)
        assert record.version==2 and record.value["状态"]=="战斗中"
    asyncio.run(run())


@pytest.mark.parametrize("side", (0,1))
def test_hosted_participant_cannot_start(services,side):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        await core.hosting.start(users[side],"hosting",("闭关",),now=datetime.now(timezone.utc))
        with pytest.raises(SectWarError,match="actor_busy"):
            await core.sect_war.accept_and_start(users[1],"accept")
    asyncio.run(run())


@pytest.mark.parametrize("race", (False,True))
def test_companion_snapshot_and_first_battle(services,monkeypatch,race):
    async def run():
        from game.core.companion.service import _instance_value
        core=services.core
        users,sects=await _prepare(core)
        cid="500011"
        definition=core.companion.definition(cid)
        instance=core.companion._new_instance(definition,None)
        value=_instance_value(instance,core.forging)
        await core.database.commit(TransactionCommand(users[0],"companion","判据准备",(
            StateMutation(users[0],"companion_active","main",{"道侣编号":cid},0),
            StateMutation(users[0],"companion_instance",cid,value,0),
            StateMutation(users[0],"companion_relation",cid,{"当前好感":100,"首次圆满时间":None,
                "首次邀约时间":datetime.now(timezone.utc).isoformat(),"赠礼累计":{}},0),
        ),{}))
        await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        if race:
            original=core.combat.execute
            async def execute(*args,**kwargs):
                result=await original(*args,**kwargs)
                row=await core.database.get(StateAddress(users[0],"companion_instance",cid))
                await core.database.commit(TransactionCommand(users[0],"change","判据准备",(
                    StateMutation(users[0],"companion_instance",cid,row.value,row.version),),{}))
                return result
            monkeypatch.setattr(core.combat,"execute",execute)
            with pytest.raises(StateConflictError):
                await core.sect_war.accept_and_start(users[1],"accept")
        else:
            result=await core.sect_war.accept_and_start(users[1],"accept")
            assert result.attacker_companion_count==1
    asyncio.run(run())


def test_accept_receipt_belongs_to_acting_leader(services):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        follower="follower-"+uuid.uuid4().hex[:10]
        await core.character.create(CharacterCreateCommand(follower,"create","随从"+"".join(chr(0x4e00+int(c,16)) for c in follower[-10:]),"男",(0,0),""))
        await core.sect.invite(users[1],follower,"invite")
        await core.sect.accept(follower,"join")
        await core.sect.join_follow(follower,"follow")
        await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        result=await core.sect_war.accept_and_start(users[1],"accept")
        assert result.defender_count==2
        assert await core.database.committed_transaction(users[1],"accept") is not None
        assert await core.database.committed_transaction(follower,"accept") is None
        assert await core.sect_war.accept_and_start(users[1],"accept")==result
    asyncio.run(run())


def test_release_does_not_clear_another_war(services):
    async def run():
        from game.core.player_state import StateTransitionCommand
        core=services.core
        users,_=await _prepare(core)
        user=users[0]
        plan=await core.player_state.plan_transition(StateTransitionCommand(user,"state","行为","520012",{"宗门战编号":"another"}))
        await core.database.commit(TransactionCommand(user,"state","判据准备",(plan.mutation,),{}))
        assert await core.sect_war._release_operations((user,),"original")==[]
        assert len(await core.sect_war._release_operations((user,),"another"))==1
    asyncio.run(run())


@pytest.mark.parametrize("action", ("reject","withdraw"))
def test_terminal_receipt_survives_disband_and_new_requests(services,action):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        actor=users[1] if action=="reject" else users[0]
        perform=getattr(core.sect_war,action)
        result=await perform(actor,"terminal")
        await core.sect.disband(actor,"disband")
        assert await perform(actor,"terminal")==result
        assert await core.sect_war.challenge(users[0],sects[1].name,"challenge")==replace(
            result,status="待应战",attacker_locked=False,defender_locked=False)
        other=core.sect_war.withdraw if action=="reject" else core.sect_war.reject
        with pytest.raises(SectWarError,match="request_conflict"):
            await other(actor,"terminal")
    asyncio.run(run())


@pytest.mark.parametrize("race", ("hosting","follow","target-disband"))
def test_challenge_commits_authority_and_sect_versions(services,monkeypatch,race):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        original=core.database.commit
        async def commit(command):
            if command.business_type=="发起宗门战":
                if race=="hosting":
                    await core.hosting.start(users[0],"hosting",("闭关",),now=datetime.now(timezone.utc))
                elif race=="follow": await core.sect.disband_follow(users[0],"disband")
                else: await core.sect.disband(users[1],"disband")
            return await original(command)
        monkeypatch.setattr(core.database,"commit",commit)
        with pytest.raises(StateConflictError):
            await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        assert await core.database.committed_transaction(users[0],"challenge") is None
        assert not any(sects[0].sect_id in (row.value["甲方"],row.value["乙方"])
                       for row in await core.database.list_shared_entities("宗门战"))
    asyncio.run(run())


@pytest.mark.parametrize("terminal", ("reject","withdraw"))
def test_terminal_wins_before_accept_commit(services,monkeypatch,terminal):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        challenge=await core.sect_war.challenge(users[0],sects[1].name,"challenge")
        before=tuple([await core.database.list_for_user(u) for u in users])
        original=core.combat.execute
        async def execute(*args,**kwargs):
            result=await original(*args,**kwargs)
            actor=users[1] if terminal=="reject" else users[0]
            await getattr(core.sect_war,terminal)(actor,"terminal")
            return result
        monkeypatch.setattr(core.combat,"execute",execute)
        with pytest.raises(StateConflictError):
            await core.sect_war.accept_and_start(users[1],"accept")
        assert tuple([await core.database.list_for_user(u) for u in users])==before
        assert (await core.database.get_shared_entity("宗门战",challenge.war_id)).value["状态"] in ("已拒绝","已撤回")
    asyncio.run(run())


def test_feature_turns_storage_conflict_into_display_error(services,monkeypatch):
    async def run():
        core=services.core
        users,sects=await _prepare(core)
        async def conflict(command): raise StateConflictError("版本竞争")
        monkeypatch.setattr(core.database,"commit",conflict)
        with pytest.raises(SectWarError,match="sect_changed") as error:
            await services.features.zongmen_zhan.challenge(users[0],sects[1].name,"challenge")
        assert services.features.zongmen_zhan.error(error.value)=="宗门事实已经变化，请重新查看。"
    asyncio.run(run())
