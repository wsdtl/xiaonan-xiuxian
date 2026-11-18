"""判据 战斗-194｜战果事务边界

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


from dataclasses import replace


from datetime import timedelta


import pytest


from game.core.character.contracts import CharacterCreateCommand


from game.core.database import StateAddress, StateConflictError, StateMutation, TransactionCommand


from game.core.exploration import ExplorationStartCommand, ExplorationConflictError


from game.core.medicine import PreparedBattleMedicine


import game.core.sect_war.service as war_module


COVERS = ('game/core/exploration/', 'game/core/sect_war/', 'game/core/asset/', 'game/core/database/', 'game/core/duel/', 'game/core/action_group/')


ALWAYS = False


async def _create(core, suffix, label):
    uid = "terminal-"+label+"-"+suffix
    display = "".join(chr(ord("甲")+int(c,16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(uid, "create-"+uid, "结算"+label+display, "男", (15,17), ""))
    reserve = await core.asset.plan_formation_reserve_acquisition(uid, "530010", "01")
    await core.database.commit(TransactionCommand(uid, "reserve", "判据准备", (reserve.operation,), {}))
    await core.formation.arm(uid, "arm", reserve.stack.state_key)
    prepared = await core.character.plan_battle_medicine(uid, medicine=PreparedBattleMedicine("120023", "01"))
    await core.database.commit(TransactionCommand(uid, "pill", "判据准备", (prepared.operation,), {}))
    return uid


async def _snapshots(core, users):
    rows = []
    for uid in users:
        rows.append(await core.database.list_for_user(uid))
    return tuple(rows)


def _fail_final_write(core, monkeypatch, business, uid):
    commit = core.database.commit
    attempts = []
    async def commit_with_conflict(command):
        if command.business_type == business:
            attempts.append(command)
            if len(attempts) == 1:
                # 在真实SQLite事务末尾制造版本冲突，前面已执行的操作必须整体回滚。
                command = replace(command, operations=(*command.operations,
                    StateMutation(uid, "terminal_conflict", "main", {}, 999)))
        return await commit(command)
    monkeypatch.setattr(core.database, "commit", commit_with_conflict)
    return attempts


@pytest.mark.parametrize("phase", ("start", "settle"))
def test_exploration_transaction_rolls_back_and_retries_once(services, monkeypatch, phase):
    async def run():
        core = services.core
        uid = await _create(core, uuid.uuid4().hex[:8], "甲")
        command = ExplorationStartCommand(uid, "start", (uid,), seed=19)
        if phase == "settle":
            started = await core.exploration.start(command)
            assert await core.formation.prepared(uid) is None
            assert (await core.character.profile(uid)).prepared_battle_medicine is None
        before = await _snapshots(core, (uid,))
        business = "普通探险开始" if phase == "start" else "普通探险结算"
        attempts = _fail_final_write(core, monkeypatch, business, uid)
        async def perform():
            if phase == "start":
                return await core.exploration.start(command)
            return await core.exploration.settle(uid, "settle", now=started.ends_at)
        with pytest.raises(ExplorationConflictError):
            await perform()
        assert await _snapshots(core, (uid,)) == before
        assert await core.database.committed_transaction(uid, "start" if phase == "start" else "settle") is None
        result = await perform()
        assert len(attempts) == 2
        after = await _snapshots(core, (uid,))
        replay = await perform()
        assert replay.replayed
        assert await _snapshots(core, (uid,)) == after
        assert len(attempts) == 2
        if phase == "start":
            assert await core.formation.prepared(uid) is None
            assert (await core.character.profile(uid)).prepared_battle_medicine is None
        else:
            recovered = await core.character.plan_battle_settlement(uid, health=1e6, soul=1e6, spirit=1e6)
            await core.database.commit(TransactionCommand(uid, "recover", "判据准备", recovered.operations, {}))
            await core.exploration.start(replace(command, request_id="next-start", seed=20))
            current = await _snapshots(core, (uid,))
            original = await perform()
            assert original.replayed and original.session_id == result.session_id
            assert await _snapshots(core, (uid,)) == current
    asyncio.run(run())


@pytest.mark.parametrize("phase", ("start", "settle"))
def test_sect_war_transaction_rolls_back_and_retries_once(services, monkeypatch, phase):
    async def run():
        core = services.core
        suffix = uuid.uuid4().hex[:8]
        users = tuple([await _create(core, suffix, label) for label in ("甲", "乙")])
        names = []
        for uid in users:
            name = (await core.character.profile(uid)).name+"宗"
            names.append(name)
            await core.sect.create(uid, "sect", name, (0,0))
            await core.sect.assemble(uid, "follow")
        war = core.sect_war
        challenge = await war.challenge(users[0], names[1], "challenge")
        if phase == "settle":
            started = await war.accept_and_start(users[1], "accept")
            monkeypatch.setattr(war_module, "_now", lambda: started.ends_at+timedelta(seconds=1))
        before = await _snapshots(core, users)
        shared_before = await core.database.get_shared_entity("宗门战", challenge.war_id)
        business = "接受并开始宗门战" if phase == "start" else "结算宗门战"
        attempts = _fail_final_write(core, monkeypatch, business, users[0])
        async def perform():
            if phase == "start":
                return await war.accept_and_start(users[1], "accept")
            return await war.current(users[0], "settle")
        with pytest.raises(StateConflictError):
            await perform()
        assert await _snapshots(core, users) == before
        assert await core.database.get_shared_entity("宗门战", challenge.war_id) == shared_before
        await perform()
        assert len(attempts) == 2
        after = await _snapshots(core, users)
        shared_after = await core.database.get_shared_entity("宗门战", challenge.war_id)
        if phase == "settle":
            await war.view(users[0], challenge.war_id)
            assert len(attempts) == 2
            assert await _snapshots(core, users) == after
            assert await core.database.get_shared_entity("宗门战", challenge.war_id) == shared_after
        else:
            for uid in users:
                assert await core.formation.prepared(uid) is None
                assert (await core.character.profile(uid)).prepared_battle_medicine is None
    asyncio.run(run())


def test_duel_invites_are_exclusive_and_accept_checks_live_admission(services, monkeypatch):
    from game.core.duel import DuelStartCommand, DuelError
    from game.core.player_state import StateTransitionCommand
    async def run():
        core = services.core
        suffix = uuid.uuid4().hex[:8]
        a, b = tuple([await _create(core, suffix, label) for label in ("丙", "丁")])
        commit = core.database.commit
        gate = asyncio.Event()
        count = 0
        async def overlap(command):
            nonlocal count
            if command.business_type == "发起切磋":
                count += 1
                if count == 2: gate.set()
                await gate.wait()
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", overlap)
        results = await asyncio.wait_for(asyncio.gather(
            core.duel.start(DuelStartCommand(a, b, "a-b")),
            core.duel.start(DuelStartCommand(b, a, "b-a")), return_exceptions=True), 15)
        assert sum(isinstance(r, DuelError) for r in results) == 1
        challenge = next(r for r in results if not isinstance(r, Exception))
        monkeypatch.setattr(core.database, "commit", commit)
        execute = core.combat.execute
        async def start_activity(request):
            result = await execute(request)
            plan = await core.player_state.plan_transition(StateTransitionCommand(
                a, "busy", "行为", "520003", {"闭关编号": "audit"}))
            await commit(TransactionCommand(a, "busy", "判据准备", (plan.mutation,), {}))
            return result
        monkeypatch.setattr(core.combat, "execute", start_activity)
        with pytest.raises(DuelError):
            await core.duel.accept(challenge.target_leader_user_id, "accept")
        assert await core.database.committed_transaction(challenge.target_leader_user_id, "accept") is None
        assert await core.database.get(StateAddress(challenge.target_leader_user_id, "duel_challenge", "main")) is not None
    asyncio.run(run())
