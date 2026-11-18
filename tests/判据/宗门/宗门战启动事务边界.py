"""判据 宗门-111｜宗门战启动事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


from game.core.character.contracts import CharacterCreateCommand


COVERS = ('game/core/sect_war/', 'game/core/sect/', 'game/core/database/')


ALWAYS = False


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
