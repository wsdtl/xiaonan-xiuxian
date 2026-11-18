"""判据 宗门-110｜万珍殿流转事务边界

域：宗门 / 万珍殿
规则来源：本宗成员捐入、宗主长老发放领取；个人与公共资产同事务。
判什么：特殊丹无品级、转移数量、阵法身份、权限关系准入竞争、回放变参、并发与回滚。
不判什么：不判美术与炼制产量；不用玩家存档。
覆盖：见 COVERS。
反例：特殊丹不能捐；发一件却回执整库；退宗仍发放；旧请求依赖当前库存。
"""
import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from game.core.asset import InventoryAdjustment
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand, StateMutation, LocationMutation
from game.core.location import SpaceChangeCommand
from game.core.sect_assets import SectAssetError
from game.features.zongmen_wanzhen import WanzhenFeatureError

COVERS = (
    "game/core/sect/", "game/core/sect_assets/", "game/features/zongmen_wanzhen/",
    "game/cmd/宗门/万珍殿/", "data/玩法/宗门/万珍殿/",
)
ALWAYS = False


async def _commit(core, user, request, operations):
    return await core.database.commit(TransactionCommand(user, request, "判据准备", tuple(operations), {}))


async def _prepare(core):
    suffix = uuid.uuid4().hex[:9]
    users = tuple(f"vault-{suffix}-{i}" for i in range(3))
    for i,user in enumerate(users):
        name = "珍主"+"".join(chr(0x4e00+int(c,16)) for c in suffix)+chr(0x4e20+i)
        await core.character.create(CharacterCreateCommand(user,"create",name,"男",(60,30),""))
    leader, elder, member = users
    sect = await core.sect.create(leader,"sect","珍宗"+suffix,(60,30))
    for user in (elder, member):
        await core.sect.invite(leader,user,"invite-"+user)
        await core.sect.accept(user,"accept")
    await core.sect.appoint_elder(leader,elder,"elder")
    for user in users:
        await core.location.change_space(SpaceChangeCommand(user,"enter",(user,),"芥子空间",sect.space_id))
    for user in users:
        plan = await core.asset.plan_inventory_changes(user,(InventoryAdjustment("100001","01",10),InventoryAdjustment("160001","",3)))
        await _commit(core,user,"items",plan.operations)
    return users,sect


async def _facts(core,users,sect):
    return (tuple([await core.database.list_for_user(u) for u in users]),
            await core.database.get_shared_entity("宗门万珍殿",sect.sect_id))


def test_special_medicine_can_be_donated(services):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        result=await core.sect_assets.donate_product(users[2],"special","丹药","160001","",2)
        assert result.entry.grade_id=="" and result.entry.quantity==2
        assert (await core.asset.inventory_stacks(users[2],"160001"))[0].quantity==1
    asyncio.run(run())


def test_grant_receipt_reports_transferred_quantity(services):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        donated=await core.sect_assets.donate_product(users[2],"donate","丹药","100001","01",5)
        result=await core.sect_assets.grant_product(users[0],"grant",users[2],donated.entry.entry_key,2)
        assert result.entry.quantity==2
        assert (await core.sect_assets.wanzhen(users[0])).entries[0].quantity==3
    asyncio.run(run())


def test_replay_after_last_entry_removed(services):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        donated=await core.sect_assets.donate_product(users[2],"donate","丹药","100001","01",1)
        result=await core.sect_assets.grant_product(users[0],"grant",users[2],donated.entry.entry_key)
        saved=await _facts(core,users,sect)
        again=await core.sect_assets.grant_product(users[0],"grant",users[2],donated.entry.entry_key)
        assert again==replace(result,replayed=True)
        assert await _facts(core,users,sect)==saved
    asyncio.run(run())


async def _fill_vault(core, user, count=3):
    return await core.sect_assets.donate_product(user,"fill","丹药","100001","01",count)


@pytest.mark.parametrize("action", ("donate", "grant", "claim"))
def test_command_replay_after_departure_and_parameter_changes(services, action):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        leader,elder,member=users
        feature=services.features.zongmen_wanzhen
        target_name=(await core.character.profile(member)).name
        if action=="donate":
            actor=member
            query="捐入 丹药 01100001 10"
        else:
            await _fill_vault(core,member,1)
            actor=elder
            query=(f"发放 {target_name} 01100001 1" if action=="grant" else "领取 01100001 1")
        result=await feature.enter(actor,"transfer",query)
        await core.sect.leave(actor,"leave")
        saved=await _facts(core,users,sect)
        again=await feature.enter(actor,"transfer",query)
        assert again.transfer==replace(result.transfer,replayed=True)
        assert await _facts(core,users,sect)==saved
        with pytest.raises(WanzhenFeatureError):
            await feature.enter(actor,"transfer",query+" 2")
        assert await _facts(core,users,sect)==saved
    asyncio.run(run())


@pytest.mark.parametrize("action", ("donate", "grant", "claim"))
@pytest.mark.parametrize("race", ("leave", "location", "hosting", "transfer", "target-leave", "read-location"))
def test_transfer_rechecks_relation_location_and_state(services,monkeypatch,action,race):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        leader,elder,member=users
        await _fill_vault(core,member)
        actor=member if action=="donate" else elder
        async def perform():
            if action=="donate":
                return await core.sect_assets.donate_product(actor,"work","丹药","100001","01",1)
            return await core.sect_assets.grant_product(actor,"work",member if action=="grant" else actor,"01100001",action="领取" if action=="claim" else "发放")
        commit=core.database.commit
        saved=None
        async def change():
            nonlocal saved
            if race=="leave": await core.sect.leave(actor,"leave")
            elif race=="target-leave": await core.sect.leave(member,"target-leave")
            elif race=="transfer": await core.sect.transfer(leader,member,"transfer")
            elif race=="hosting": await core.hosting.start(actor,"hosting",("闭关",),now=datetime.now(timezone.utc))
            else:
                location=await core.location.current(actor)
                await _commit(core,actor,"move",(LocationMutation(actor,(60,30),location.version),))
            saved=await _facts(core,users,sect)
        if race=="read-location":
            original=core.sect_assets._product_take if action=="donate" else core.sect_assets._product_give
            async def planning(*args,**kwargs):
                await change()
                return await original(*args,**kwargs)
            monkeypatch.setattr(core.sect_assets,"_product_take" if action=="donate" else "_product_give",planning)
        else:
            async def interleave(command):
                if command.business_type=="万珍殿流转": await change()
                return await commit(command)
            monkeypatch.setattr(core.database,"commit",interleave)
        with pytest.raises(SectAssetError): await perform()
        assert saved is not None and await _facts(core,users,sect)==saved
        assert await core.database.committed_transaction(actor,"work") is None
    asyncio.run(run())


@pytest.mark.parametrize("action", ("donate", "grant", "claim"))
def test_failed_final_write_and_concurrent_retry(services,monkeypatch,action):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        leader,elder,member=users
        await _fill_vault(core,member,1)
        actor=member if action=="donate" else elder
        feature=services.features.zongmen_wanzhen
        query=("捐入 丹药 01100001 1" if action=="donate" else
               f"发放 {member} 01100001 1" if action=="grant" else "领取 01100001 1")
        async def perform(): return await feature.enter(actor,"work",query)
        saved=await _facts(core,users,sect)
        commit=core.database.commit
        async def fail(command):
            if command.business_type=="万珍殿流转":
                command=replace(command,operations=(*command.operations,StateMutation(actor,"vault_probe","absent",{},999)))
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database,"commit",fail)
            with pytest.raises(WanzhenFeatureError): await perform()
        assert await _facts(core,users,sect)==saved
        assert await core.database.committed_transaction(actor,"work") is None
        count,ready=0,asyncio.Event()
        async def synchronized(command):
            nonlocal count
            if command.business_type=="万珍殿流转":
                count+=1
                if count==2:ready.set()
                await asyncio.wait_for(ready.wait(),10)
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database,"commit",synchronized)
            results=await asyncio.gather(perform(),perform())
        assert {row.transfer.replayed for row in results}=={False,True}
        assert replace(results[0].transfer,replayed=False)==replace(results[1].transfer,replayed=False)
        stacks=await core.asset.inventory_stacks(member if action!="claim" else elder,"100001")
        assert sum(row.quantity for row in stacks)==(8 if action=="donate" else 10 if action=="grant" else 11)
    asyncio.run(run())


@pytest.mark.parametrize("actor_index", (0,1,2))
def test_permission_and_insufficient_quantity(services,actor_index):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        await _fill_vault(core,users[2],2)
        saved=await _facts(core,users,sect)
        actor=users[actor_index]
        with pytest.raises(SectAssetError):
            await core.sect_assets.grant_product(actor,"too-much",actor,"01100001",3)
        assert await _facts(core,users,sect)==saved
        if actor_index==2:
            with pytest.raises(SectAssetError):
                await core.sect_assets.grant_product(actor,"deny",actor,"01100001",1)
        else:
            result=await core.sect_assets.grant_product(actor,"allowed",actor,"01100001",1)
            assert result.entry.quantity==1
    asyncio.run(run())


@pytest.mark.parametrize("grade", ("01","05"))
def test_formation_treasure_identity_round_trip(services,grade):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        user=users[2]
        materials={"灵植":"100","兽宝":"100","灵矿":"100"} if grade=="05" else None
        stacks=[]
        for index,treasure in enumerate(("540001","540002")):
            plan=await core.asset.plan_formation_reserve_acquisition(user,"530001",grade,materials=materials,treasure_id=treasure,modifiers={"伤害倍率":"1.2"})
            await _commit(core,user,"formation-"+str(index),(plan.operation,))
            stacks.append(plan.stack)
        feature=services.features.zongmen_wanzhen
        for index,stack in enumerate(stacks):
            await feature.enter(user,"donate-"+str(index),"捐入 阵法 "+stack.state_key)
        entries=(await core.sect_assets.wanzhen(users[0])).entries
        assert len(entries)==2 and {row.treasure_id for row in entries}=={"540001","540002"}
        assert len({row.entry_key for row in entries})==2
        for index,entry in enumerate(entries):
            await feature.enter(users[1],"grant-"+str(index),f"发放 {user} {entry.entry_key}")
        for stack in stacks:
            after=await core.asset.formation_reserve_stack(user,stack.state_key)
            assert after.quantity==1 and after.treasure_id==stack.treasure_id
            assert after.materials==stack.materials and after.modifiers==stack.modifiers
        assert not (await core.sect_assets.wanzhen(users[0])).entries
    asyncio.run(run())


def test_special_medicine_and_law_command_round_trip(services):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        law=await core.asset.plan_law_reserve_acquisition(users[2],"700001",2)
        await _commit(core,users[2],"law",(law.operation,))
        f=services.features.zongmen_wanzhen
        for index,(category,identifier) in enumerate((("丹药","160001"),("器律","700001"))):
            donated=await f.enter(users[2],"donate-"+str(index),f"捐入 {category} {identifier} 2")
            assert donated.transfer.entry.grade_id=="" and donated.transfer.entry.quantity==2
            result=await f.enter(users[0],"claim-"+str(index),f"领取 {identifier} 2")
            assert result.transfer.entry.quantity==2
            assert not (await core.sect_assets.wanzhen(users[0])).entries
        assert (await core.asset.law_reserve_stack(users[0],"700001")).quantity==2
        assert sum(row.quantity for row in await core.asset.inventory_stacks(users[0],"160001"))==5
    asyncio.run(run())


@pytest.mark.parametrize("changed", ("quantity", "target", "entry", "action"))
def test_direct_request_parameter_changes_rejected(services,changed):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        await _fill_vault(core,users[2],3)
        await core.sect_assets.grant_product(users[0],"once",users[2],"01100001",1)
        saved=await _facts(core,users,sect)
        with pytest.raises(SectAssetError):
            await core.sect_assets.grant_product(users[0],"once",
                users[0] if changed in ("target","action") else users[2],
                "160001" if changed=="entry" else "01100001",
                2 if changed=="quantity" else 1,
                action="领取" if changed=="action" else "发放")
        assert await _facts(core,users,sect)==saved
    asyncio.run(run())


def test_remote_busy_recipient_allowed_but_cross_sect_refused(services):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        await _fill_vault(core,users[2],2)
        loc=await core.location.current(users[2])
        await _commit(core,users[2],"remote",(LocationMutation(users[2],(60,30),loc.version),))
        await core.hosting.start(users[2],"hosting",("闭关",),now=datetime.now(timezone.utc))
        result=await core.sect_assets.grant_product(users[0],"allowed",users[2],"01100001")
        assert result.entry.quantity==1
        await core.sect.leave(users[1],"leave")
        saved=await _facts(core,users,sect)
        with pytest.raises(SectAssetError):
            await core.sect_assets.grant_product(users[0],"deny",users[1],"01100001")
        assert await _facts(core,users,sect)==saved
    asyncio.run(run())


def test_view_and_new_write_have_distinct_admission(services,monkeypatch):
    async def run():
        import json
        from game.cmd.宗门.万珍殿 import site,reply
        core=services.core
        users,sect=await _prepare(core)
        f=services.features.zongmen_wanzhen
        result=await f.enter(users[2],"donate","捐入 丹药 160001 1")
        await core.hosting.start(users[2],"hosting",("闭关",),now=datetime.now(timezone.utc))
        await services.features.wangye.set_public(users[2],"public",True)
        monkeypatch.setattr(site,"current_game_services",lambda: services)
        response=await site.wanzhen_data("user:"+users[2])
        data=json.loads(response.body)
        assert response.status_code==200 and data["notice"]==""
        special=next(row for row in data["items"] if row["id"]=="160001")
        assert special["grade"]=="" and special["quantity"]==2
        again=await f.enter(users[2],"donate","捐入 丹药 160001 1")
        assert again.transfer==replace(result.transfer,replayed=True)
        assert reply.transferred(f.copy(),again.transfer) is not None
        with pytest.raises(WanzhenFeatureError):
            await f.enter(users[2],"new","捐入 丹药 160001 1")
    asyncio.run(run())


def test_incomplete_vault_fact_rejected_without_default(services):
    async def run():
        from game.core.database import SharedEntityMutation
        core=services.core
        users,sect=await _prepare(core)
        await _fill_vault(core,users[2],2)
        record=await core.database.get_shared_entity("宗门万珍殿",sect.sect_id)
        value=dict(record.value)
        entries=dict(value["条目"])
        entry=dict(entries["01100001"])
        entry.pop("灵宝编号")
        entries["01100001"]=entry
        value["条目"]=entries
        await _commit(core,users[0],"invalid",(SharedEntityMutation("宗门万珍殿",sect.sect_id,value,record.version),))
        saved=await _facts(core,users,sect)
        with pytest.raises(SectAssetError):
            await core.sect_assets.grant_product(users[0],"deny",users[2],"01100001")
        assert await _facts(core,users,sect)==saved
    asyncio.run(run())


def test_distinct_claim_requests_cannot_take_last_item_twice(services,monkeypatch):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        await _fill_vault(core,users[2],1)
        commit=core.database.commit
        count,ready=0,asyncio.Event()
        async def synchronized(command):
            nonlocal count
            if command.business_type=="万珍殿流转":
                count+=1
                if count==2: ready.set()
                await asyncio.wait_for(ready.wait(),10)
            return await commit(command)
        with monkeypatch.context() as patch:
            patch.setattr(core.database,"commit",synchronized)
            results=await asyncio.gather(*(
                core.sect_assets.grant_product(actor,"claim",actor,"01100001",action="领取")
                for actor in users[:2]),return_exceptions=True)
        assert sum(not isinstance(row,Exception) for row in results)==1
        assert sum(isinstance(row,SectAssetError) for row in results)==1
        assert not (await core.sect_assets.wanzhen(users[0])).entries
        quantities=[sum(row.quantity for row in await core.asset.inventory_stacks(user,"100001")) for user in users[:2]]
        assert sum(quantities)==21
    asyncio.run(run())


def test_holy_medicine_can_transfer_multiple_units(services):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        plan=await core.asset.plan_inventory_changes(users[2],(InventoryAdjustment("100001","05",3),))
        await _commit(core,users[2],"holy",plan.operations)
        entry=(await core.sect_assets.donate_product(users[2],"donate","丹药","100001","05",3)).entry
        result=await core.sect_assets.grant_product(users[0],"grant",users[0],entry.entry_key,3)
        assert result.entry.quantity==3 and result.entry.grade_id=="05"
        saved=await _facts(core,users,sect)
        with pytest.raises(SectAssetError):
            await core.sect_assets.donate_product(users[2],"bad-special","丹药","160001","01",1)
        assert await _facts(core,users,sect)==saved
    asyncio.run(run())


def test_disband_during_first_donation_does_not_recreate_vault(services,monkeypatch):
    async def run():
        core=services.core
        users,sect=await _prepare(core)
        commit=core.database.commit
        saved=None
        async def interleave(command):
            nonlocal saved
            if command.business_type=="万珍殿流转":
                await core.sect.disband(users[0],"disband")
                saved=await _facts(core,users,sect)
            return await commit(command)
        monkeypatch.setattr(core.database,"commit",interleave)
        with pytest.raises(SectAssetError):
            await core.sect_assets.donate_product(users[2],"work","丹药","100001","01",1)
        assert await _facts(core,users,sect)==saved
        assert await core.database.get_shared_entity("宗门万珍殿",sect.sect_id) is None
    asyncio.run(run())


@pytest.mark.parametrize("empty_vault_exists", (False,True))
def test_donation_after_disband_planning_preserves_sect(services,monkeypatch,empty_vault_exists):
    async def run():
        from game.core.sect import SectConflictError
        core=services.core
        users,sect=await _prepare(core)
        if empty_vault_exists:
            await _fill_vault(core,users[2],1)
            await core.sect_assets.grant_product(users[0],"empty",users[2],"01100001")
        commit=core.sect._commit
        saved=None
        async def interleave(command):
            nonlocal saved
            if command.business_type=="解散宗门":
                await core.sect_assets.donate_product(users[2],"donate-race","丹药","100001","01",1)
                saved=await _facts(core,users,sect)
            return await commit(command)
        monkeypatch.setattr(core.sect,"_commit",interleave)
        with pytest.raises(SectConflictError): await core.sect.disband(users[0],"disband")
        assert await _facts(core,users,sect)==saved
        assert await core.sect.sect(sect.sect_id) is not None
        assert (await core.sect_assets.wanzhen(users[0])).entries[0].quantity==1
        assert await core.database.committed_transaction(users[0],"disband") is None
    asyncio.run(run())
