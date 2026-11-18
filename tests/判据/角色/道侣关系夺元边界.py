"""判据 角色-158｜道侣关系夺元边界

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


from game.core.asset import InventoryAdjustment


from game.core.character.contracts import CharacterCreateCommand


from game.core.companion.service import _instance_value


from game.core.database import StateMutation, TransactionCommand


from game.features.daolv_jiejiao import CompanionGiftRequest, CompanionInvitationRequest, CompanionFarewellRequest, CompanionInteractionError


from game.features.tongquetai import TongquetaiRequest, TongquetaiError, TongquetaiConflictError


COVERS = ('game/core/companion/', 'game/core/cultivation_transfer/', 'game/core/asset/', 'game/core/database/', 'game/features/daolv_jiejiao/', 'game/features/tongquetai/')


ALWAYS = False


BUSINESS = {"gift": "道侣赠礼", "invite": "邀约道侣", "farewell": "暂别道侣", "护契": "铜雀台夺元", "离契": "铜雀台夺元"}


async def _commit(core, game_user_id, request_id, operations):
    return await core.database.commit(TransactionCommand(game_user_id, request_id, "判据准备", tuple(operations), {}))


async def _prepare(services, *, active=True, first=False):
    core = services.core
    suffix = uuid.uuid4().hex[:10]
    game_user_id = "relationship-" + suffix
    name = "道契" + "".join(chr(ord("甲") + int(c, 16)) for c in suffix)
    definition = core.companion.definition("500001")
    gender = "女" if definition.gender == "男" else "男"
    await core.character.create(CharacterCreateCommand(game_user_id, "create", name, gender, (24, 55), ""))
    operations = []
    for companion_id in ("500001", "500002"):
        definition = core.companion.definition(companion_id)
        if not first:
            instance = replace(core.companion._new_instance(definition, None), level=3, experience=9,
                               weapon_level=9, weapon_experience=7, automatic_medicine=False)
            operations.append(StateMutation(game_user_id, "companion_instance", companion_id, _instance_value(instance, core.forging), 0))
        operations.append(StateMutation(game_user_id, "companion_relation", companion_id,
            {"当前好感": 100, "首次圆满时间": None,
             "首次邀约时间": None if first else "2026-01-01T00:00:00+00:00", "赠礼累计": {}}, 0))
    if active:
        operations.append(StateMutation(game_user_id, "companion_active", "main", {"道侣编号": "500001"}, 0))
    await _commit(core, game_user_id, "seed", operations)
    item_id = sorted(core.companion.definition("500001").favorite_item_ids)[0]
    plan = await core.asset.plan_inventory_changes(game_user_id, (InventoryAdjustment(item_id, "01", 3), InventoryAdjustment("160003", "", 2)))
    await _commit(core, game_user_id, "grant", plan.operations)
    return game_user_id, item_id


async def _perform(services, game_user_id, item_id, action, request_id="action"):
    feature = services.features.daolv_jiejiao
    if action == "gift":
        return await feature.gift(CompanionGiftRequest(game_user_id, request_id, "500001", item_id, "01", 1))
    if action == "invite":
        return await feature.invite(CompanionInvitationRequest(game_user_id, request_id, "500001"))
    if action == "farewell":
        return await feature.farewell(CompanionFarewellRequest(game_user_id, request_id, "500001"))
    return await services.features.tongquetai.settle(TongquetaiRequest(game_user_id, request_id, action))


async def _facts(core, game_user_id):
    return (tuple((row.address.state_type, row.address.state_key, row.value, row.version)
                  for row in await core.database.list_for_user(game_user_id)), await core.location.current(game_user_id))


@pytest.mark.parametrize("action", ('gift', '护契'))
def test_last_write_failure_rolls_back_all_facts_and_can_retry(services, monkeypatch, action):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        before = await _facts(core, game_user_id)
        commit = core.database.commit
        async def fail(command):
            if command.business_type == BUSINESS[action]:
                command = replace(command, operations=command.operations + (StateMutation(game_user_id, "test-final", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises((CompanionInteractionError, TongquetaiError, TongquetaiConflictError)):
            await _perform(services, game_user_id, item_id, action)
        assert await _facts(core, game_user_id) == before
        assert await core.database.committed_transaction(game_user_id, "action") is None
        monkeypatch.setattr(core.database, "commit", commit)
        assert not (await _perform(services, game_user_id, item_id, action)).replayed
    asyncio.run(run())
