"""判据 角色-156｜培养升阶事务边界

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


from game.core.database import StateAddress, StateMutation, TransactionCommand


from game.features.renwu_peiyang import CharacterBreakthroughRequest, CharacterLawRequest, CharacterCultivationFeatureError, CharacterCultivationConflictError


from game.features.daolv_peiyang import CompanionBreakthroughRequest, CompanionLawRequest, CompanionCultivationFeatureError, CompanionCultivationConflictError


from game.features.shengjie import ShengjieError


COVERS = ('game/core/character/', 'game/core/companion/', 'game/core/promotion/', 'game/core/asset/', 'game/core/database/', 'game/features/renwu_peiyang/', 'game/features/daolv_peiyang/', 'game/features/shengjie/')


ALWAYS = False


KINDS = ("人物突破", "道侣突破", "人物覆炼", "道侣覆炼", "物品升阶")


ERRORS = (CharacterCultivationFeatureError, CompanionCultivationFeatureError, CharacterCultivationConflictError, CompanionCultivationConflictError, ShengjieError)


async def _commit(core, user, request, operations):
    return await core.database.commit(TransactionCommand(user, request, "判据准备", tuple(operations), {}))


async def _companion(core, user, companion_id="500001", *, active_version=0):
    definition = core.companion.definition(companion_id)
    instance = core.companion._new_instance(definition, None)
    realm = core.growth.realm(instance.realm_id)
    instance = replace(instance, level=realm.maximum_level, weapon_stage="法宝")
    await _commit(core, user, "companion-" + companion_id, (
        StateMutation(user, "companion_instance", companion_id, _instance_value(instance, core.forging), 0),
        StateMutation(user, "companion_active", "main", {"道侣编号": companion_id}, active_version),
        StateMutation(user, "companion_relation", companion_id, {"当前好感": 100, "首次圆满时间": None,
            "首次邀约时间": "2026-11-18T00:00:00+00:00", "赠礼累计": {}}, 0)))


async def _prepare(services, kind, grade="01"):
    core = services.core
    suffix = uuid.uuid4().hex[:10]
    user = "cultivation-" + suffix
    name = "培养" + "".join(chr(ord("甲") + int(c, 16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(user, "create-" + user, name, "男", (60, 30), ""))
    if kind.startswith("道侣"):
        await _companion(core, user)
    if kind == "人物突破":
        snapshot = await core.database.get(StateAddress(user, "character", "main"))
        value = dict(snapshot.value)
        value["等级"] = core.growth.realm(value["境界"]).maximum_level
        await _commit(core, user, "top", (StateMutation(user, "character", "main", value, snapshot.version),))
    if kind == "人物覆炼":
        snapshot = await core.database.get(StateAddress(user, "weapon", "main"))
        value = dict(snapshot.value)
        value["实例"] = {key: dict(row) for key, row in value["实例"].items()}
        value["实例"][value["装备"]]["器阶"] = "法宝"
        await _commit(core, user, "weapon-stage", (StateMutation(user, "weapon", "main", value, snapshot.version),))
    if kind.endswith("突破"):
        plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("140001", grade, 2),))
        await _commit(core, user, "grant", plan.operations)
    elif kind.endswith("覆炼"):
        plan = await core.asset.plan_law_reserve_acquisition(user, "700001", 2)
        await _commit(core, user, "grant", (plan.operation,))
    else:
        plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("200001", "01", 3),))
        await _commit(core, user, "grant", plan.operations)
    return user


async def _perform(services, user, kind, request="cultivate", value=1):
    if kind == "人物突破":
        return await services.features.renwu_peiyang.breakthrough(CharacterBreakthroughRequest(user, request, "140001"))
    if kind == "道侣突破":
        return await services.features.daolv_peiyang.breakthrough(CompanionBreakthroughRequest(user, request, "140001"))
    if kind == "人物覆炼":
        return await services.features.renwu_peiyang.forge_law(CharacterLawRequest(user, request, "700001", value))
    if kind == "道侣覆炼":
        return await services.features.daolv_peiyang.forge_law(CompanionLawRequest(user, request, "700001", value))
    return await services.features.shengjie.upgrade(user, request, "200001", "01", "02", value)


@pytest.mark.parametrize("kind", KINDS)
def test_last_sql_failure_rolls_back_then_retry_succeeds_once(services, monkeypatch, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        saved = await core.database.list_for_user(user)
        commit = core.database.commit
        attempts = []
        async def failing(command):
            if command.business_type == kind:
                attempts.append(command)
                if len(attempts) == 1:
                    command = replace(command, operations=(*command.operations,
                        StateMutation(user, "cultivation_probe", "missing", {}, 999)))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", failing)
        with pytest.raises(ERRORS):
            await _perform(services, user, kind)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "cultivate") is None
        assert not (await _perform(services, user, kind)).replayed
        saved = await core.database.list_for_user(user)
        assert (await _perform(services, user, kind)).replayed
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


def test_weapon_switch_checks_activity_at_commit_and_replays_original_target(services, monkeypatch):
    from game.core.player_state import StateTransitionCommand
    async def run():
        core = services.core
        user = await _prepare(services, "物品升阶")
        original_uid = (await core.character.profile(user)).weapon.uid
        uids, mutation, _ = await core.character.plan_weapon_batch(user, (("710001", "法宝", 7),))
        await _commit(core, user, "spare", (mutation,))
        feature = services.features.renwu_peiyang
        commit = core.database.commit
        async def interrupt(command):
            if command.business_type == "装备武器":
                plan = await core.player_state.plan_transition(StateTransitionCommand(
                    user, "busy", "行为", "520003", {"闭关编号": "audit"}))
                await commit(TransactionCommand(user, "busy", "判据准备", (plan.mutation,), {}))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", interrupt)
        with pytest.raises(CharacterCultivationConflictError):
            await feature.equip_weapon(user, "equip", uids[0])
        assert (await core.character.profile(user)).weapon.uid == original_uid
        assert await core.database.committed_transaction(user, "equip") is None
        monkeypatch.setattr(core.database, "commit", commit)
        await core.player_state.finish_behavior(user, "finish")
        saved = await feature.equip_weapon(user, "equip", uids[0])
        await feature.equip_weapon(user, "equip-back", original_uid)
        assert dict(await feature.equip_weapon(user, "equip", uids[0])) == dict(saved)
        assert (await core.character.profile(user)).weapon.uid == original_uid
        with pytest.raises(CharacterCultivationConflictError):
            await feature.equip_weapon(user, "equip", original_uid)
    asyncio.run(run())
