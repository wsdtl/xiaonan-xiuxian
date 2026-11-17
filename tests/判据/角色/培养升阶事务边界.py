"""判据 角色-156｜培养升阶事务边界

域：角色 / 培养 / 升阶
规则来源：培养与升阶消耗、实例变更同事务；请求重放不重复执行。
判什么：人物与道侣突破、器律覆炼、物品升阶的交割、重放、变参、并发、末条失败回滚及实例归属。
不判什么：不重做道侣初始黄品、武器独立成长和物品数值平衡。
覆盖：见 COVERS。
反例：回放接受布尔孔位；高品丹扣除却未计入永久属性；换同行后旧请求无法恢复。
"""
import asyncio
import math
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

COVERS = ("game/core/character/", "game/core/companion/", "game/core/promotion/",
          "game/features/renwu_peiyang/", "game/features/daolv_peiyang/", "game/features/shengjie/",
          "game/cmd/修行/道侣培养/", "game/cmd/use_reply.py")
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
def test_consumption_result_and_replay_agree(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        stones = await core.asset.spirit_stone_balance(user)
        result = await _perform(services, user, kind)
        assert not result.replayed
        if kind.endswith("突破"):
            assert sum(row.quantity for row in await core.asset.inventory_stacks(user, "140001")) == 1
            if kind.startswith("人物"):
                assert result.profile.realm_id == "510002"
            else:
                assert result.view.instance.realm_id == "510002"
            assert await core.asset.spirit_stone_balance(user) == stones
        elif kind.endswith("覆炼"):
            assert (await core.asset.law_reserve_stack(user, "700001")).quantity == 1
            if kind.startswith("人物"):
                assert (await core.character.profile(user)).weapon.equipped_laws[0].content_id == "700001"
            else:
                assert (await core.companion.active_instance(user)).instance.weapon_laws[0] == "700001"
        else:
            assert sum(row.quantity for row in await core.asset.inventory_stacks(user, "200001") if row.grade.grade_id == "01") == 2
            assert sum(row.quantity for row in await core.asset.inventory_stacks(user, "200001") if row.grade.grade_id == "02") == 1
            assert stones - await core.asset.spirit_stone_balance(user) == result.total_cost
        saved = await core.database.list_for_user(user)
        replay = await _perform(services, user, kind)
        assert replace(replay, replayed=False) == result
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["人物覆炼", "道侣覆炼", "物品升阶"])
@pytest.mark.parametrize("bad", [True, 1.0])
def test_replay_does_not_accept_invalid_numeric_types(services, kind, bad):
    async def run():
        user = await _prepare(services, kind)
        await _perform(services, user, kind)
        saved = await services.core.database.list_for_user(user)
        with pytest.raises(ERRORS):
            await _perform(services, user, kind, value=bad)
        assert await services.core.database.list_for_user(user) == saved
    asyncio.run(run())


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


@pytest.mark.parametrize("kind", ["人物突破", "道侣突破"])
def test_breakthrough_consumes_grade_multiplier(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind, "05")
        if kind == "道侣突破":
            before = (await core.companion.active_instance(user)).instance
            attributes = dict(before.attributes)
            level = before.level
            permanent = 12
        else:
            before = await core.database.get(StateAddress(user, "character", "main"))
            attributes = before.value["属性"]
            level = before.value["等级"]
            permanent = 12
            effect = await core.innate_treasure.effect(user, "人物突破")
            if effect is not None and effect[1].ability == "提高永久属性":
                permanent += max(1, math.ceil(12 * float(effect[1].values["比例"])))
        result = await _perform(services, user, kind)
        if kind == "道侣突破":
            after = (await core.companion.active_instance(user)).instance
            updated = dict(after.attributes)
            gained = after.level - level
        else:
            after = await core.database.get(StateAddress(user, "character", "main"))
            updated = after.value["属性"]
            gained = after.value["等级"] - level
        growth = core.growth.cultivator_attribute_growth(gained)
        assert float(updated["气血上限"]) - float(attributes["气血上限"]) == permanent * float(core.asset.grade("05").ability_multiplier) + float(growth.get("气血上限", 0))
        assert result.medicine_grade == core.asset.grade("05").name
        assert sum(row.quantity for row in await core.asset.inventory_stacks(user, "140001")) == 1
    asyncio.run(run())


def test_weapon_switch_keeps_old_receipt_bound_to_original_instance(services):
    async def run():
        core = services.core
        user = await _prepare(services, "人物覆炼")
        first = await _perform(services, user, "人物覆炼")
        original_uid = first.weapon_uid
        assert original_uid == first.profile.weapon.uid
        uids, mutation, _ = await core.character.plan_weapon_batch(user, (("710001", "法宝", 1),))
        await _commit(core, user, "spare", (mutation,))
        equip = await core.character.plan_weapon_equip(user, weapon_uid=uids[0])
        await _commit(core, user, "equip", (equip,))
        saved = await core.database.list_for_user(user)
        replay = await _perform(services, user, "人物覆炼")
        assert replay.weapon_uid == original_uid
        assert replay.profile.weapon.uid == uids[0]
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["道侣突破", "道侣覆炼"])
def test_companion_switch_keeps_original_receipt(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        first = await _perform(services, user, kind)
        active = await core.database.get(StateAddress(user, "companion_active", "main"))
        await _companion(core, user, "500002", active_version=active.version)
        saved = await core.database.list_for_user(user)
        replay = await _perform(services, user, kind)
        assert replay.companion_id == first.companion_id == "500001"
        assert replay.companion_name == first.companion_name
        assert replay.view.instance.companion_id == "500002"
        if kind == "道侣突破":
            assert replay.realm_name == first.realm_name
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_overlapping_same_request_delivers_once(services, monkeypatch, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        commit = core.database.commit
        gate = asyncio.Event()
        count = 0
        async def overlapping(command):
            nonlocal count
            if command.business_type == kind:
                count += 1
                if count == 2:
                    gate.set()
                await gate.wait()
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", overlapping)
        results = await asyncio.wait_for(asyncio.gather(
            _perform(services, user, kind), _perform(services, user, kind), return_exceptions=True), 15)
        assert any(not isinstance(row, Exception) and not row.replayed for row in results), results
        assert all(not isinstance(row, Exception) or isinstance(row, ERRORS) for row in results), results
        if kind.endswith("突破"):
            assert sum(row.quantity for row in await core.asset.inventory_stacks(user, "140001")) == 1
        elif kind.endswith("覆炼"):
            assert (await core.asset.law_reserve_stack(user, "700001")).quantity == 1
        else:
            assert sum(row.quantity for row in await core.asset.inventory_stacks(user, "200001") if row.grade.grade_id == "02") == 1
        saved = await core.database.list_for_user(user)
        assert (await _perform(services, user, kind)).replayed
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_changed_request_parameters_never_write(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        await _perform(services, user, kind)
        saved = await core.database.list_for_user(user)
        if kind == "人物突破":
            actions = [lambda: services.features.renwu_peiyang.breakthrough(CharacterBreakthroughRequest(user, "cultivate", "140002"))]
        elif kind == "道侣突破":
            actions = [lambda: services.features.daolv_peiyang.breakthrough(CompanionBreakthroughRequest(user, "cultivate", "140002"))]
        elif kind == "人物覆炼":
            actions = [lambda: services.features.renwu_peiyang.forge_law(CharacterLawRequest(user, "cultivate", "700002", 1)),
                       lambda: _perform(services, user, kind, value=2)]
        elif kind == "道侣覆炼":
            actions = [lambda: services.features.daolv_peiyang.forge_law(CompanionLawRequest(user, "cultivate", "700002", 1)),
                       lambda: _perform(services, user, kind, value=2)]
        else:
            actions = [lambda: _perform(services, user, kind, value=2),
                       lambda: services.features.shengjie.upgrade(user, "cultivate", "200002", "01", "02", 1),
                       lambda: services.features.shengjie.upgrade(user, "cultivate", "200001", "02", "03", 1),
                       lambda: services.features.shengjie.upgrade(user, "cultivate", "200001", "01", "03", 1)]
        for action in actions:
            with pytest.raises(ERRORS):
                await action()
            assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_missing_consumable_has_no_partial_writes(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        if kind.endswith("突破"):
            plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("140001", "01", -2),))
            operations = plan.operations
        elif kind.endswith("覆炼"):
            first = await core.asset.plan_law_reserve_consumption(user, "700001")
            await _commit(core, user, "remove-first", (first.operation,))
            second = await core.asset.plan_law_reserve_consumption(user, "700001")
            operations = (second.operation,)
        else:
            plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("200001", "01", -3),))
            operations = plan.operations
        await _commit(core, user, "remove-consumables", operations)
        saved = await core.database.list_for_user(user)
        with pytest.raises(ERRORS):
            await _perform(services, user, kind)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "cultivate") is None
    asyncio.run(run())


def test_upgrade_without_money_preserves_items(services):
    async def run():
        core = services.core
        user = await _prepare(services, "物品升阶")
        plan = await core.asset.plan_spirit_stone_change(user, -await core.asset.spirit_stone_balance(user))
        await _commit(core, user, "empty-purse", plan.operations)
        saved = await core.database.list_for_user(user)
        with pytest.raises(ShengjieError):
            await _perform(services, user, "物品升阶")
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["人物突破", "道侣突破", "人物覆炼", "道侣覆炼"])
def test_ineligible_instance_preserves_consumables(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        if kind.startswith("人物"):
            category = "character" if kind.endswith("突破") else "weapon"
            snapshot = await core.database.get(StateAddress(user, category, "main"))
            value = dict(snapshot.value)
            if kind.endswith("突破"):
                value["等级"] = 1
            else:
                value["实例"] = {key: dict(row) for key, row in value["实例"].items()}
                value["实例"][value["装备"]]["器阶"] = "灵器"
            mutation = StateMutation(user, category, "main", value, snapshot.version)
        else:
            snapshot = await core.database.get(StateAddress(user, "companion_instance", "500001"))
            value = dict(snapshot.value)
            if kind.endswith("突破"):
                value["等级"] = 1
            else:
                value["武器"] = dict(value["武器"])
                value["武器"]["器阶"] = "灵器"
            mutation = StateMutation(user, "companion_instance", "500001", value, snapshot.version)
        await _commit(core, user, "ineligible", (mutation,))
        saved = await core.database.list_for_user(user)
        with pytest.raises(ERRORS):
            await _perform(services, user, kind, value=2 if kind.endswith("覆炼") else 1)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "cultivate") is None
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["人物突破", "道侣突破"])
def test_breakthrough_consumes_lowest_available_grade(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("140001", "05", 1),))
        await _commit(core, user, "grant-high", plan.operations)
        result = await _perform(services, user, kind)
        assert result.medicine_grade == core.asset.grade("01").name
        held = {row.grade.grade_id: row.quantity for row in await core.asset.inventory_stacks(user, "140001")}
        assert held == {"01": 1, "05": 1}
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["人物覆炼", "道侣突破", "道侣覆炼"])
def test_target_switch_during_commit_never_consumes_or_mutates_either_target(services, monkeypatch, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        if kind == "人物覆炼":
            uids, mutation, _ = await core.character.plan_weapon_batch(user, (("710001", "法宝", 1),))
            await _commit(core, user, "spare", (mutation,))
        commit = core.database.commit
        switched = False
        after_switch = None
        async def switching(command):
            nonlocal switched, after_switch
            if command.business_type == kind and not switched:
                switched = True
                if kind == "人物覆炼":
                    equip = await core.character.plan_weapon_equip(user, weapon_uid=uids[0])
                    await _commit(core, user, "switch-during", (equip,))
                else:
                    active = await core.database.get(StateAddress(user, "companion_active", "main"))
                    await _companion(core, user, "500002", active_version=active.version)
                after_switch = await core.database.list_for_user(user)
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", switching)
        with pytest.raises(ERRORS):
            await _perform(services, user, kind)
        assert switched and await core.database.list_for_user(user) == after_switch
        assert await core.database.committed_transaction(user, "cultivate") is None
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_replay_survives_exhausted_consumables(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        first = await _perform(services, user, kind)
        if kind.endswith("突破"):
            plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("140001", "01", -1),))
            operations = plan.operations
        elif kind.endswith("覆炼"):
            plan = await core.asset.plan_law_reserve_consumption(user, "700001")
            operations = (plan.operation,)
        else:
            plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("200001", "01", -2),))
            operations = plan.operations
        await _commit(core, user, "empty-stock", operations)
        saved = await core.database.list_for_user(user)
        replay = await _perform(services, user, kind)
        assert replay.replayed
        if kind == "物品升阶":
            assert replace(replay, replayed=False) == first
        elif kind.endswith("突破"):
            assert replay.medicine_grade == first.medicine_grade
        else:
            assert (replay.slot, replay.law_name) == (first.slot, first.law_name)
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_request_number_used_by_another_business_is_rejected(services, kind):
    async def run():
        core = services.core
        user = await _prepare(services, kind)
        plan = await core.asset.plan_spirit_stone_change(user, 1)
        await _commit(core, user, "cultivate", plan.operations)
        saved = await core.database.list_for_user(user)
        with pytest.raises(ERRORS):
            await _perform(services, user, kind)
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("kind", ["道侣突破", "道侣覆炼", "人物覆炼"])
def test_original_receipt_facts_survive_later_changes(services, monkeypatch, kind, legacy):
    async def run():
        from game.cmd.修行.道侣培养.reply import breakthrough
        from game.cmd.use_reply import law
        from message import render_local_message
        core = services.core
        user = await _prepare(services, kind)
        first = await _perform(services, user, kind)
        if kind == "人物覆炼":
            uids, mutation, _ = await core.character.plan_weapon_batch(user, (("710001", "法宝", 1),))
            await _commit(core, user, "spare", (mutation,))
            equip = await core.character.plan_weapon_equip(user, weapon_uid=uids[0])
            await _commit(core, user, "equip", (equip,))
        else:
            snapshot = await core.database.get(StateAddress(user, "companion_instance", "500001"))
            value = dict(snapshot.value)
            value["境界"] = "510003"
            value["等级"] = 11
            await _commit(core, user, "later-growth", (StateMutation(user, "companion_instance", "500001", value, snapshot.version),))
            active = await core.database.get(StateAddress(user, "companion_active", "main"))
            await _companion(core, user, "500002", active_version=active.version)
        if legacy:
            original = core.database.committed_transaction
            async def old_receipt(owner, request):
                result = await original(owner, request)
                if result is not None and request == "cultivate":
                    payload = dict(result.payload)
                    for field in ("武器实例", "道侣名称", "突破后境界", "丹药名称"):
                        payload.pop(field, None)
                    return replace(result, payload=payload)
                return result
            monkeypatch.setattr(core.database, "committed_transaction", old_receipt)
        saved = await core.database.list_for_user(user)
        if legacy:
            with pytest.raises(ERRORS):
                await _perform(services, user, kind)
            assert await core.database.list_for_user(user) == saved
            return
        replay = await _perform(services, user, kind)
        assert replay.replayed
        if kind == "人物覆炼":
            assert replay.weapon_uid == first.weapon_uid
            assert replay.profile.weapon.uid == uids[0]
        else:
            assert replay.companion_id == first.companion_id
            assert replay.companion_name == first.companion_name
            feature = services.features.daolv_peiyang
            if kind == "道侣突破":
                assert replay.realm_name == first.realm_name
                assert render_local_message(breakthrough(feature, replay)) == render_local_message(breakthrough(feature, first))
            else:
                assert render_local_message(law(feature, replay)) == render_local_message(law(feature, first))
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())
