"""判据 宗门-110｜万珍殿流转事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


from dataclasses import replace


import pytest


from game.core.asset import InventoryAdjustment


from game.core.character.contracts import CharacterCreateCommand


from game.core.database import TransactionCommand, StateMutation


from game.core.location import SpaceChangeCommand


from game.features.zongmen_wanzhen import WanzhenFeatureError


COVERS = ('game/core/sect_assets/', 'game/core/sect/', 'game/core/asset/', 'game/core/database/')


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


async def _fill_vault(core, user, count=3):
    return await core.sect_assets.donate_product(user,"fill","丹药","100001","01",count)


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
