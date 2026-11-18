"""判据 角色-159｜生育求子传位边界

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import pytest


COVERS = ('game/core/character/', 'game/core/bloodline/', 'game/core/asset/', 'game/core/database/', 'game/features/hunpei/', 'game/features/xuemai/')


ALWAYS = False


from dataclasses import replace


from datetime import datetime, timezone


import uuid


from game.core.character.contracts import CharacterCreateCommand


from game.core.asset import InventoryAdjustment


from game.core.database import StateMutation, TransactionCommand


from game.core.companion.service import _instance_value


from game.features.hunpei import HunpeiError


async def _person(services, gender="男"):
    core = services.core
    suffix = uuid.uuid4().hex[:10]
    game_user_id = "birth-" + suffix
    name = "生育" + "".join(chr(0x4e00 + int(char, 16)) for char in suffix)
    await core.character.create(CharacterCreateCommand(game_user_id, "create", name, gender, (52, 35), ""))
    plan = await core.asset.plan_inventory_changes(game_user_id, (InventoryAdjustment("160001", "", 3),))
    await core.database.commit(TransactionCommand(game_user_id, "grant", "判据准备", plan.operations, {}))
    return game_user_id


async def _mate(services, game_user_id, gender):
    core = services.core
    definition = next(core.companion.definition(f"50{index:04d}") for index in range(1, 56)
        if core.companion.definition(f"50{index:04d}").gender != gender
        and (gender == "男" or core.companion.definition(f"50{index:04d}").race != "人族"))
    instance = core.companion._new_instance(definition, None)
    await core.database.commit(TransactionCommand(game_user_id, "mate", "判据准备", (
        StateMutation(game_user_id, "companion_active", "main", {"道侣编号": definition.companion_id}, 0),
        StateMutation(game_user_id, "companion_instance", definition.companion_id, _instance_value(instance, core.forging), 0),
        StateMutation(game_user_id, "companion_relation", definition.companion_id,
            {"当前好感": 100, "首次圆满时间": None, "首次邀约时间": datetime.now(timezone.utc).isoformat(), "赠礼累计": {}}, 0),
    ), {}))
    return definition


async def _facts(core, game_user_id):
    return (tuple((row.address.state_type, row.address.state_key, row.value, row.version)
                  for row in await core.database.list_for_user(game_user_id)), await core.location.current(game_user_id))


def test_birth_last_write_failure_rolls_back_genealogy_inventory_and_mate_dna(services, monkeypatch):
    async def run():
        core = services.core
        game_user_id = await _person(services)
        mate = await _mate(services, game_user_id, "男")
        before = await _facts(core, game_user_id)
        dna_before = await core.bloodline.companion_dna(mate.companion_id)
        commit = core.database.commit
        async def fail(command):
            if command.business_type == "婚配生育":
                command = replace(command, operations=command.operations + (StateMutation(game_user_id, "last", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(HunpeiError):
            await services.features.hunpei.birth(game_user_id, "birth")
        assert await _facts(core, game_user_id) == before
        assert await core.bloodline.companion_dna(mate.companion_id) == dna_before
        assert await core.database.committed_transaction(game_user_id, "birth") is None
        monkeypatch.setattr(core.database, "commit", commit)
        assert not (await services.features.hunpei.birth(game_user_id, "birth")).replayed
    asyncio.run(run())


def test_succession_failure_rolls_back_identity_dna_and_genealogy(services, monkeypatch):
    async def run():
        core = services.core; person = await _person(services)
        await _mate(services, person, "男")
        born = await services.features.hunpei.birth(person, "birth")
        before = await _facts(core, person); commit = core.database.commit
        async def fail(command):
            if command.business_type == "血脉传位":
                command = replace(command, operations=command.operations + (StateMutation(person, "last", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        from game.features.xuemai import XuemaiError
        with pytest.raises(XuemaiError):
            await services.features.xuemai.succession(person, born.newborn.code, "succession")
        assert await _facts(core, person) == before
    asyncio.run(run())
