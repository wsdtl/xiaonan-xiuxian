"""判据 炼制-002｜个人炼制事务边界

域：炼制
规则来源：个人炼制材料、灵石和产出同事务；重复请求只恢复原回执。
判什么：真实配方扣材产出、灵宝返矿、材料耗尽后的玩法回放、变参冲突、失败回滚及重试。
不判什么：不判宗门设施、品级水桶和炼制数值平衡。
覆盖：见 COVERS。
反例：返矿覆盖批量数；重复请求因材料不足不返回原结果；事务末条失败仍扣材料。
"""
import asyncio
from dataclasses import replace
import uuid

import pytest

from game.core.asset import InventoryAdjustment
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateAddress, StateMutation, TransactionCommand
from game.core.alchemy import AlchemyError, AlchemyConflictError
from game.core.forging import ForgingError, ForgingConflictError
from game.core.formation import FormationError, FormationConflictError

COVERS = ("game/core/alchemy/", "game/core/forging/", "game/core/formation/",
          "game/features/liandan/", "game/features/lianqi/", "game/features/lianzhen/",
          "data/玩法/炼制/炼丹/", "data/玩法/炼制/炼器/", "data/玩法/炼制/炼阵/")
ALWAYS = False


async def _create(core):
    suffix = uuid.uuid4().hex[:10]
    user = "craft-" + suffix
    name = "炼者" + "".join(chr(ord("甲") + int(c, 16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(user, "create-" + user, name, "男", (60, 30), ""))
    return user


async def _grant(core, user, materials):
    plan = await core.asset.plan_inventory_changes(user, tuple(materials))
    money = await core.asset.plan_spirit_stone_change(user, 100000)
    await core.database.commit(TransactionCommand(user, "grant", "判据准备", plan.operations + money.operations, {}))


async def _prepare(core, kind, quantity=1, grade="01", treasure=""):
    user = await _create(core)
    if kind == "炼丹":
        requirements = core.alchemy.requirements("100001", quantity)
    elif kind == "炼器":
        requirements = core.forging.requirements("700001", quantity)
    else:
        requirements = ()
    defaults = {"灵植": "200001", "兽宝": "210001", "灵矿": "220032"}
    if kind == "炼阵":
        materials = [InventoryAdjustment(item, grade, count) for item, count in
                     (("210001", 100), ("200001", 100), ("220032", 100), ("220086", 100))]
    else:
        materials = [InventoryAdjustment(row.item_id or defaults[row.category], grade, row.quantity) for row in requirements]
    await _grant(core, user, materials)
    if treasure:
        for request, method in (("acquire", core.innate_treasure.plan_acquire), ("equip", core.innate_treasure.plan_equip)):
            plan = await method(user, treasure)
            await core.database.commit(TransactionCommand(user, request, "判据准备", (plan.operation,), {}))
    return user


async def _craft(core, user, kind, request="craft", quantity=1):
    if kind == "炼丹":
        return await core.alchemy.refine(user, request, "100001", quantity=quantity)
    if kind == "炼器":
        return await core.forging.forge(user, request, "700001", quantity)
    return await core.formation.form(user, request, "530001", "黄品")


@pytest.mark.parametrize("kind", ["炼丹", "炼器"])
def test_replay_rejects_changed_batch_quantity(services, kind):
    async def run():
        core = services.core
        user = await _prepare(core, kind, 3)
        result = await _craft(core, user, kind, quantity=3)
        saved = await core.database.list_for_user(user)
        assert replace(await _craft(core, user, kind, quantity=3), replayed=False) == result
        with pytest.raises((AlchemyConflictError, ForgingConflictError)):
            await _craft(core, user, kind, quantity=2)
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


def test_forging_treasure_returns_minerals_without_changing_batch(services):
    async def run():
        core = services.core
        user = await _prepare(core, "炼器", 5, treasure="540002")
        result = await _craft(core, user, "炼器", quantity=5)
        assert result.treasure_activation is not None
        assert result.preview.quantity == 5
        assert result.quantity_after - result.quantity_before == 5
        assert (await core.asset.law_reserve_stack(user, "700001")).quantity == 5
        remaining = 0
        for item in ("220020", "220038"):
            remaining += sum(s.quantity for s in await core.asset.inventory_stacks(user, item))
        assert remaining == 3  # 正式灵宝返还 ceil(20 * .15)
        saved = await core.database.list_for_user(user)
        assert replace(await _craft(core, user, "炼器", quantity=5), replayed=False) == result
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["炼丹", "炼器", "炼阵"])
def test_feature_replay_survives_exhausted_materials(services, kind):
    async def run():
        core = services.core
        user = await _prepare(core, kind)
        if kind == "炼阵":
            preview = await core.formation.preview(user, "530001", "黄品")
            entries = (await core.asset.snapshot(user)).entries
            needed = {}
            for material in preview.materials:
                key = (material.item_id, material.grade_id)
                needed[key] = needed.get(key, 0) + material.quantity
            extra = [InventoryAdjustment(e.content_id, e.grade_id, needed.get((e.content_id, e.grade_id), 0) - e.quantity)
                     for e in entries if e.subcategory in {"灵植", "兽宝", "灵矿"}]
            plan = await core.asset.plan_inventory_changes(user, tuple(extra))
            await core.database.commit(TransactionCommand(user, "trim", "判据准备", plan.operations, {}))
            feature, method, query = services.features.lianzhen, "enter", "530001"
        else:
            feature = services.features.liandan if kind == "炼丹" else services.features.lianqi
            method, query = "enter_direct", "100001" if kind == "炼丹" else "700001"
        first = await getattr(feature, method)(user, "craft", query)
        assert first.result is not None and not first.result.replayed
        saved = await core.database.list_for_user(user)
        replay = await getattr(feature, method)(user, "craft", query)
        assert replay.result is not None and replay.result.replayed
        assert replay.result.quantity_after == first.result.quantity_after
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


def test_formation_replay_uses_original_request_instead_of_output_grade(services):
    async def run():
        core = services.core
        user = await _prepare(core, "炼阵", grade="02")
        result = await _craft(core, user, "炼阵")
        assert result.preview.grade_name == "玄品"
        saved = await core.database.list_for_user(user)
        replay = await _craft(core, user, "炼阵")
        assert replay.replayed and replay.reserve_key == result.reserve_key
        with pytest.raises(FormationConflictError):
            await core.formation.form(user, "craft", "530001", "黄品", {"兽宝": 1, "灵矿": 1, "灵植": 1})
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["炼丹", "炼器", "炼阵"])
def test_last_sql_failure_rolls_back_then_retry_delivers_once(services, monkeypatch, kind):
    async def run():
        core = services.core
        user = await _prepare(core, kind)
        saved = await core.database.list_for_user(user)
        commit = core.database.commit
        attempted = []
        async def failing(command):
            if command.business_type == kind:
                attempted.append(command)
                if len(attempted) == 1:
                    command = replace(command, operations=(*command.operations,
                        StateMutation(user, "craft_probe", "missing", {}, 999)))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", failing)
        with pytest.raises((AlchemyConflictError, ForgingConflictError, FormationConflictError)):
            await _craft(core, user, kind)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "craft") is None
        result = await _craft(core, user, kind)
        assert not result.replayed and result.quantity_after - result.quantity_before == 1
        saved = await core.database.list_for_user(user)
        assert (await _craft(core, user, kind)).replayed
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["炼丹", "炼器", "炼阵"])
def test_missing_materials_never_write(services, kind):
    async def run():
        core = services.core
        user = await _create(core)
        saved = await core.database.list_for_user(user)
        with pytest.raises((AlchemyError, ForgingError, FormationError)):
            await _craft(core, user, kind)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "craft") is None
    asyncio.run(run())


def test_directed_and_generic_material_requirements_share_one_stock(services):
    async def run():
        core = services.core
        user = await _create(core)
        await _grant(core, user, [InventoryAdjustment(item, "01", count) for item, count in
                                 (("200008", 6), ("220032", 6), ("210001", 4))])
        saved = await core.database.list_for_user(user)
        preview = await core.alchemy.preview(user, "160001")
        assert not preview.can_refine
        assert sum(m.quantity for m in preview.materials if m.item_id == "200008") == 6
        with pytest.raises(AlchemyError):
            await core.alchemy.refine(user, "short", "160001")
        assert await core.database.list_for_user(user) == saved
        plan = await core.asset.plan_inventory_changes(user, (InventoryAdjustment("200008", "01", 2),))
        await core.database.commit(TransactionCommand(user, "topup", "判据准备", plan.operations, {}))
        result = await core.alchemy.refine(user, "craft", "160001")
        assert result.quantity_after - result.quantity_before == 1
        assert result.preview.medicine_grade_id == ""
        output = await core.database.get(StateAddress(user, "inventory", "160001"))
        assert output.value == {"编号": "160001", "数量": 1}
        assert (await core.alchemy.refine(user, "craft", "160001")).replayed
        assert not await core.asset.inventory_stacks(user, "200008")
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["炼丹", "炼器", "炼阵"])
def test_receipt_matches_materials_money_and_output(services, kind):
    async def run():
        core = services.core
        user = await _prepare(core, kind, 3)
        before = {(e.content_id, e.grade_id): e.quantity for e in (await core.asset.snapshot(user)).entries}
        stones = await core.asset.spirit_stone_balance(user)
        result = await _craft(core, user, kind, quantity=3)
        after = {(e.content_id, e.grade_id): e.quantity for e in (await core.asset.snapshot(user)).entries}
        materials = (result.preview.beast_materials + result.preview.mineral_materials if kind == "炼器"
                     else result.preview.materials)
        consumed = {}
        for row in materials:
            key = (row.item_id, row.grade_id)
            consumed[key] = consumed.get(key, 0) + row.quantity
        for key, quantity in consumed.items():
            assert before[key] - after.get(key, 0) == quantity
        assert stones - await core.asset.spirit_stone_balance(user) == result.preview.spirit_stone_cost
        expected = 1 if kind == "炼阵" else 3
        assert result.quantity_after - result.quantity_before == expected
        if kind == "炼丹":
            assert sum(s.quantity for s in await core.asset.inventory_stacks(user, "100001")) == result.quantity_after
        elif kind == "炼器":
            assert (await core.asset.law_reserve_stack(user, "700001")).quantity == result.quantity_after
        else:
            assert (await core.asset.formation_reserve_stack(user, result.reserve_key)).quantity == result.quantity_after
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["炼丹", "炼器", "炼阵"])
def test_concurrent_same_request_never_duplicates_output(services, monkeypatch, kind):
    async def run():
        core = services.core
        user = await _prepare(core, kind, 2)
        commit = core.database.commit
        ready = asyncio.Event()
        attempts = []
        async def synchronized(command):
            if command.business_type == kind:
                attempts.append(command)
                if len(attempts) == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), 10)
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", synchronized)
        results = await asyncio.gather(_craft(core, user, kind), _craft(core, user, kind), return_exceptions=True)
        successful = [result for result in results if not isinstance(result, BaseException)]
        assert successful
        for result in results:
            if isinstance(result, BaseException):
                assert isinstance(result, (AlchemyConflictError, ForgingConflictError, FormationConflictError))
        saved = await core.database.list_for_user(user)
        replay = await _craft(core, user, kind)
        assert replay.replayed and replay.quantity_after - replay.quantity_before == 1
        assert await core.database.list_for_user(user) == saved
        if kind == "炼丹":
            assert sum(s.quantity for s in await core.asset.inventory_stacks(user, "100001")) == 1
        elif kind == "炼器":
            assert (await core.asset.law_reserve_stack(user, "700001")).quantity == 1
        else:
            assert (await core.asset.formation_reserve_stack(user, replay.reserve_key)).quantity == 1
    asyncio.run(run())


@pytest.mark.parametrize("treasure", ["", "540003"])
def test_formation_replay_preserves_original_preview(services, treasure):
    async def run():
        core = services.core
        user = await _prepare(core, "炼阵", treasure=treasure)
        result = await _craft(core, user, "炼阵")
        replay = await _craft(core, user, "炼阵")
        for field in result.preview.__dataclass_fields__:
            assert getattr(replay.preview, field) == getattr(result.preview, field), field
        assert replace(replay, replayed=False) == result
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["炼丹", "炼器", "炼阵"])
def test_insufficient_money_preserves_all_materials(services, kind):
    async def run():
        core = services.core
        user = await _prepare(core, kind)
        balance = await core.asset.spirit_stone_balance(user)
        plan = await core.asset.plan_spirit_stone_change(user, -balance)
        await core.database.commit(TransactionCommand(user, "drain", "判据准备", plan.operations, {}))
        saved = await core.database.list_for_user(user)
        with pytest.raises((AlchemyError, ForgingError, FormationError)):
            await _craft(core, user, kind)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "craft") is None
    asyncio.run(run())


@pytest.mark.parametrize("treasure,output,returned", [("540001", 3, 1), ("540012", 4, 0)])
def test_alchemy_treasure_receipt_matches_net_assets(services, treasure, output, returned):
    async def run():
        core = services.core
        user = await _prepare(core, "炼丹", 3, treasure=treasure)
        result = await _craft(core, user, "炼丹", quantity=3)
        assert result.treasure_activation is not None
        assert result.preview.quantity == 3
        assert result.quantity_after - result.quantity_before == output
        assert sum(s.quantity for s in await core.asset.inventory_stacks(user, "100001")) == output
        entries = (await core.asset.snapshot(user)).entries
        assert sum(e.quantity for e in entries if e.subcategory in {"灵矿", "灵植", "兽宝"}) == returned
        saved = await core.database.list_for_user(user)
        assert replace(await _craft(core, user, "炼丹", quantity=3), replayed=False) == result
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())


def test_incomplete_formation_receipt_is_rejected(services, monkeypatch):
    async def run():
        core = services.core
        user = await _prepare(core, "炼阵", grade="02")
        result = await _craft(core, user, "炼阵")
        lookup = core.database.committed_transaction
        async def legacy(game_user_id, request_id):
            committed = await lookup(game_user_id, request_id)
            if request_id == "craft" and committed is not None:
                payload = {key: value for key, value in committed.payload.items() if key not in {"请求", "审材面板"}}
                return replace(committed, payload=payload)
            return committed
        monkeypatch.setattr(core.database, "committed_transaction", legacy)
        saved = await core.database.list_for_user(user)
        with pytest.raises(FormationConflictError):
            await _craft(core, user, "炼阵")
        with pytest.raises(FormationConflictError):
            await core.formation.form(user, "craft", "530001", "黄品", {"兽宝": 4, "灵矿": 8, "灵植": 6})
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())
