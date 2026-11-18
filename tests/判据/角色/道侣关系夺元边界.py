"""判据 角色-158｜道侣关系夺元边界

域：角色 / 道侣 / 铜雀台
规则来源：道侣个人实例、首次圆满终身一次、原事务回放与夺元完整交割。
判什么：赠礼与同行回放、变参拒绝、个人归属、准入竞争、夺元目标快照及整笔回滚。
不判什么：不涉及地图绘制、战斗数值平衡或玩家存档。
覆盖：见 COVERS。
反例：赠礼重放再扣库存；回执写甲却重置乙；重置计划构造失败。
"""
import asyncio
from dataclasses import replace
from datetime import datetime, timezone
import uuid

import pytest

from game.core.asset import InventoryAdjustment
from game.core.character.contracts import CharacterCreateCommand
from game.core.companion.service import _instance_value
from game.core.database import LocationMutation, StateAddress, StateConflictError, StateMutation, TransactionCommand
from game.core.retreat import RetreatStartCommand
from game.core.world import LocationQuery
from game.features.daolv_jiejiao import CompanionGiftRequest, CompanionInvitationRequest, CompanionFarewellRequest, CompanionInteractionError
from game.features.tongquetai import TongquetaiRequest, TongquetaiError, TongquetaiConflictError

COVERS = ("game/core/companion/", "game/features/daolv_jiejiao/", "game/features/tongquetai/",
          "game/core/cultivation_transfer/", "game/app.py", "data/玩法/关系/道侣结交/",
          "data/玩法/特殊地点/铜雀台/")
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
    plan = await core.asset.plan_inventory_changes(game_user_id, (InventoryAdjustment(item_id, "01", 3), InventoryAdjustment("160003", "01", 2)))
    await _commit(core, game_user_id, "grant", plan.operations)
    return game_user_id, item_id


async def _home(core, game_user_id, companion_id="500001", *, space_type="地表"):
    current = await core.location.current(game_user_id)
    xy = core.world.locate(LocationQuery(location_name=core.companion.definition(companion_id).location_name)).xy
    await _commit(core, game_user_id, "home-" + uuid.uuid4().hex, (LocationMutation(game_user_id, xy, current.version, space_type, "test" if space_type != "地表" else ""),))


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


def test_gift_replays_original_reward_even_when_inventory_gone_and_target_far(services):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        first = await _perform(services, game_user_id, item_id, "gift")
        assert first.first_full and first.reward_quantity > 0
        plan = await core.asset.plan_inventory_changes(game_user_id, (InventoryAdjustment(item_id, "01", -2),))
        await _commit(core, game_user_id, "empty", plan.operations)
        await _perform(services, game_user_id, item_id, "farewell", "leave")
        before = await _facts(core, game_user_id)
        replay = await _perform(services, game_user_id, item_id, "gift")
        assert replay.replayed
        for field in ("affection_before", "affection_after", "affection_gain", "first_full", "reward_item", "reward_grade", "reward_quantity", "dialogue"):
            assert getattr(replay, field) == getattr(first, field)
        assert await _facts(core, game_user_id) == before
    asyncio.run(run())


@pytest.mark.parametrize("field,value", (("quantity", 2), ("grade", "02"), ("companion", "500002"), ("item", "200001")))
def test_gift_replay_rejects_parameter_changes(services, field, value):
    async def run():
        game_user_id, item_id = await _prepare(services)
        request = CompanionGiftRequest(game_user_id, "gift", "500001", item_id, "01", 1)
        await services.features.daolv_jiejiao.gift(request)
        before = await _facts(services.core, game_user_id)
        with pytest.raises(CompanionInteractionError):
            await services.features.daolv_jiejiao.gift(replace(request, **{field: value}))
        assert await _facts(services.core, game_user_id) == before
    asyncio.run(run())


@pytest.mark.parametrize("quantity", (True, 0, -1, 1.5, "1"))
def test_gift_requires_integer_quantity_before_any_branch(services, quantity):
    async def run():
        game_user_id, item_id = await _prepare(services)
        with pytest.raises(CompanionInteractionError):
            await services.features.daolv_jiejiao.gift(CompanionGiftRequest(game_user_id, "invalid", "500001", "200001", "01", quantity))
        assert await services.core.database.committed_transaction(game_user_id, "invalid") is None
    asyncio.run(run())


def test_invitation_farewell_and_old_requests_do_not_change_new_companion(services):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services, active=False, first=True)
        await _home(core, game_user_id)
        first = await _perform(services, game_user_id, item_id, "invite", "invite-first")
        assert first.first_invitation and not first.already_active
        initial = await core.companion.instance(game_user_id, "500001")
        await _perform(services, game_user_id, item_id, "farewell", "farewell-first")
        await _home(core, game_user_id, "500002")
        # 初次性别限制先通过关系事实解除，测试重点是旧请求不换回目标。
        relation = await core.database.get(StateAddress(game_user_id, "companion_relation", "500002"))
        definition = core.companion.definition("500002")
        instance = core.companion._new_instance(definition, None)
        value = dict(relation.value); value["首次邀约时间"] = "2026-11-18T00:00:00+00:00"
        await _commit(core, game_user_id, "known-second", (StateMutation(game_user_id, "companion_relation", "500002", value, relation.version), StateMutation(game_user_id, "companion_instance", "500002", _instance_value(instance, core.forging), 0)))
        await services.features.daolv_jiejiao.invite(CompanionInvitationRequest(game_user_id, "invite-second", "500002"))
        before = await _facts(core, game_user_id)
        for action, request_id in (("invite", "invite-first"), ("farewell", "farewell-first")):
            replay = await _perform(services, game_user_id, item_id, action, request_id)
            assert replay.replayed
            if action == "invite":
                assert replay.first_invitation and replay.instance.companion_id == "500001"
        assert (await core.companion.active(game_user_id)).companion_id == "500002"
        assert await _facts(core, game_user_id) == before
        assert (await core.companion.instance(game_user_id, "500001")) == initial
    asyncio.run(run())


@pytest.mark.parametrize("action", ("gift", "invite", "farewell", "护契", "离契"))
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


@pytest.mark.parametrize("mode", ("护契", "离契"))
def test_transfer_resource_reset_preservation_and_original_target_replay(services, mode):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        before = await core.companion.instance(game_user_id, "500001")
        affection = await core.companion.relation(game_user_id, "500001")
        # 突破永久加成与等级成长都应丢弃。
        altered = replace(before, attributes={**before.attributes, "力量": before.attributes["力量"] + 123}, breakthrough_records=({"目标境界": before.realm_id},))
        await _commit(core, game_user_id, "permanent", (StateMutation(game_user_id, "companion_instance", "500001", _instance_value(altered, core.forging), before.version),))
        result = await _perform(services, game_user_id, item_id, mode)
        preview_values = core.cultivation_transfer.values(level=3, experience=9)
        assert result.offered == (preview_values.protected_amount if mode == "护契" else preview_values.severed_amount)
        after = await core.companion.instance(game_user_id, "500001")
        assert after.level == 1 and after.experience == 0 and after.breakthrough_records == ()
        assert after.attributes == core.companion._initial_attributes(core.companion.definition("500001"))
        for field in ("gender", "cultivation", "cultivation_grades", "weapon_id", "weapon_level", "weapon_experience", "weapon_stage", "weapon_laws", "automatic_medicine", "prepared_battle_medicine", "five_elements"):
            assert getattr(after, field) == getattr(before, field)
        relation = await core.companion.relation(game_user_id, "500001")
        stock = sum(row.quantity for row in await core.asset.inventory_stacks(game_user_id, "160003"))
        if mode == "护契":
            assert stock == 1 and relation.current_affection == affection.current_affection
            assert relation.first_invited_at != affection.first_invited_at
            await _perform(services, game_user_id, item_id, "farewell", "leave")
        else:
            assert stock == 2 and relation.current_affection == 0
        await _home(core, game_user_id, "500002")
        await services.features.daolv_jiejiao.invite(CompanionInvitationRequest(game_user_id, "new-target", "500002"))
        facts = await _facts(core, game_user_id)
        replay = await _perform(services, game_user_id, item_id, mode)
        assert replay == replace(result, replayed=True)
        assert await _facts(core, game_user_id) == facts
        with pytest.raises((TongquetaiError, TongquetaiConflictError)):
            await _perform(services, game_user_id, item_id, "离契" if mode == "护契" else "护契")
    asyncio.run(run())


@pytest.mark.parametrize("mode", ("护契", "离契"))
@pytest.mark.parametrize("race", ("target", "growth", "location", "activity"))
def test_transfer_rejects_changed_snapshot_instead_of_mixing_targets(services, monkeypatch, mode, race):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        original = core.character.plan_absorb_experience
        expected = None
        async def interleave(*args, **kwargs):
            nonlocal expected
            plan = await original(*args, **kwargs)
            if race == "target":
                active = await core.companion.active(game_user_id)
                await _commit(core, game_user_id, "switch", (StateMutation(game_user_id, "companion_active", "main", {"道侣编号": "500002"}, active.version),))
            elif race == "growth":
                current = await core.companion.instance(game_user_id, "500001")
                await _commit(core, game_user_id, "growth", (StateMutation(game_user_id, "companion_instance", "500001", _instance_value(replace(current, experience=999), core.forging), current.version),))
            elif race == "location":
                current = await core.location.current(game_user_id)
                await _commit(core, game_user_id, "move", (LocationMutation(game_user_id, (15, 17), current.version),))
            else:
                await core.hosting.start(game_user_id, "host", ("闭关",), now=datetime.now(timezone.utc))
            expected = await _facts(core, game_user_id)
            return plan
        monkeypatch.setattr(core.character, "plan_absorb_experience", interleave)
        with pytest.raises((TongquetaiError, TongquetaiConflictError)):
            await _perform(services, game_user_id, item_id, mode)
        assert expected is not None and await _facts(core, game_user_id) == expected
        assert await core.database.committed_transaction(game_user_id, "action") is None
    asyncio.run(run())


@pytest.mark.parametrize("action", ("gift", "invite", "farewell", "护契", "离契"))
@pytest.mark.parametrize("busy", ("activity", "hosting"))
def test_features_enforce_action_guard_inside_business(services, action, busy):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        now = datetime.now(timezone.utc)
        if busy == "activity":
            current = await core.location.current(game_user_id)
            await _commit(core, game_user_id, "retreat-location", (LocationMutation(game_user_id, (15, 17), current.version),))
            await core.retreat.start(RetreatStartCommand(game_user_id, "busy", (game_user_id,), 3, now))
        else:
            await core.hosting.start(game_user_id, "host", ("闭关",), now=now)
        before = await _facts(core, game_user_id)
        with pytest.raises((CompanionInteractionError, TongquetaiError, TongquetaiConflictError)):
            await _perform(services, game_user_id, item_id, action)
        assert await _facts(core, game_user_id) == before
    asyncio.run(run())


@pytest.mark.parametrize("action", ("gift", "invite", "farewell", "护契", "离契"))
def test_simultaneous_same_request_commits_once_and_replays(services, action):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        results = await asyncio.gather(*(_perform(services, game_user_id, item_id, action) for _ in range(2)), return_exceptions=True)
        assert any(not isinstance(row, Exception) for row in results)
        assert all(not isinstance(row, Exception) or isinstance(row, (CompanionInteractionError, TongquetaiError, TongquetaiConflictError)) for row in results)
        before = await _facts(core, game_user_id)
        assert (await _perform(services, game_user_id, item_id, action)).replayed
        assert await _facts(core, game_user_id) == before
    asyncio.run(run())


@pytest.mark.parametrize("action", ("gift", "invite", "护契", "离契"))
def test_space_coordinates_do_not_grant_surface_access(services, action):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services, active=action in ("护契", "离契"))
        if action in ("gift", "invite"):
            await _home(core, game_user_id, space_type="宗门")
        else:
            current = await core.location.current(game_user_id)
            await _commit(core, game_user_id, "space", (LocationMutation(game_user_id, current.xy, current.version, "宗门", "test"),))
        with pytest.raises((CompanionInteractionError, TongquetaiError, TongquetaiConflictError)):
            await _perform(services, game_user_id, item_id, action)
    asyncio.run(run())


def test_gift_bonus_fact_and_personal_instances_do_not_cross_users(services, monkeypatch):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        other, _ = await _prepare(services)
        untouched = await _facts(core, other)
        original = core.innate_treasure.effect
        async def effect(user, node):
            if user == game_user_id and node == "道侣赠礼":
                from types import SimpleNamespace
                return SimpleNamespace(treasure_id="test", name="赠礼宝", authority="赠礼"), SimpleNamespace(ability="提高偏爱好感", values={"比例": 0.5})
            return await original(user, node)
        monkeypatch.setattr(core.innate_treasure, "effect", effect)
        first = await _perform(services, game_user_id, item_id, "gift")
        assert first.affection_gain == 15 and first.treasure_activation is not None
        replay = await _perform(services, game_user_id, item_id, "gift")
        assert replay.treasure_activation == first.treasure_activation
        assert await _facts(core, other) == untouched
    asyncio.run(run())


@pytest.mark.parametrize("action,missing", (("gift", "原好感"), ("invite", "首次邀约"),
    ("farewell", "话语"), ("护契", "丹药品级"), ("离契", "原好感")))
def test_incomplete_result_facts_are_rejected_without_fallback(services, monkeypatch, action, missing):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        await _perform(services, game_user_id, item_id, action)
        before = await _facts(core, game_user_id)
        original = core.database.committed_transaction
        async def broken(*args, **kwargs):
            result = await original(*args, **kwargs)
            if result is not None and result.receipt.request_id == "action":
                result = replace(result, payload={key: value for key, value in result.payload.items() if key != missing})
            return result
        monkeypatch.setattr(core.database, "committed_transaction", broken)
        with pytest.raises((CompanionInteractionError, TongquetaiError, TongquetaiConflictError)):
            await _perform(services, game_user_id, item_id, action)
        assert await _facts(core, game_user_id) == before
    asyncio.run(run())


def test_home_gift_implicit_grade_replays_and_full_reward_is_lifetime_once(services):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services, active=False)
        await _home(core, game_user_id)
        request = CompanionGiftRequest(game_user_id, "implicit", "500001", item_id, "", 1)
        first = await services.features.daolv_jiejiao.gift(request)
        assert first.first_full
        second = await services.features.daolv_jiejiao.gift(replace(request, request_id="next", quantity=2))
        assert not second.first_full and second.reward_quantity == 0
        relation = await core.companion.relation(game_user_id, "500001")
        assert relation.gift_totals["01" + item_id] == 3
        before = await _facts(core, game_user_id)
        replay = await services.features.daolv_jiejiao.gift(request)
        assert replay.first_full and replay.replayed and replay.reward_quantity == first.reward_quantity
        assert await _facts(core, game_user_id) == before
    asyncio.run(run())


def test_first_invitation_all_three_writes_rollback_then_reuse_original_instance(services, monkeypatch):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services, active=False, first=True)
        await _home(core, game_user_id)
        before = await _facts(core, game_user_id)
        original = core.database.commit
        async def fail(command):
            if command.business_type == "邀约道侣":
                command = replace(command, operations=command.operations + (StateMutation(game_user_id, "final", "main", {}, 999),))
            return await original(command)
        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(CompanionInteractionError):
            await _perform(services, game_user_id, item_id, "invite")
        assert await _facts(core, game_user_id) == before
        monkeypatch.setattr(core.database, "commit", original)
        first = await _perform(services, game_user_id, item_id, "invite")
        assert first.first_invitation
        instance = await core.companion.instance(game_user_id, "500001")
        await _perform(services, game_user_id, item_id, "farewell", "leave")
        again = await _perform(services, game_user_id, item_id, "invite", "again")
        assert not again.first_invitation
        assert again.instance.attributes == instance.attributes
        assert again.instance.weapon_id == instance.weapon_id
    asyncio.run(run())


@pytest.mark.parametrize("action", ("gift", "invite", "farewell"))
def test_interaction_activity_start_during_commit_refuses_whole_operation(services, monkeypatch, action):
    async def run():
        core = services.core
        game_user_id, item_id = await _prepare(services)
        original = core.database.commit
        expected = None
        async def interleave(command):
            nonlocal expected
            if command.business_type == BUSINESS[action]:
                await core.hosting.start(game_user_id, "host", ("闭关",), now=datetime.now(timezone.utc))
                expected = await _facts(core, game_user_id)
            return await original(command)
        monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(CompanionInteractionError):
            await _perform(services, game_user_id, item_id, action)
        assert expected is not None and await _facts(core, game_user_id) == expected
        assert await core.database.committed_transaction(game_user_id, "action") is None
    asyncio.run(run())
