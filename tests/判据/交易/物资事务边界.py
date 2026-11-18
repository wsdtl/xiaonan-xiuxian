"""判据 交易-103｜物资事务边界

域：交易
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


from game.core.character import CharacterStateError


from game.core.character.contracts import CharacterCreateCommand


from game.core.database import StateMutation, TransactionCommand


from game.core.gift import GiftError, GiftSendCommand


from game.core.trade.contracts import TradeConflictError, TradePurchaseCommand


from game.features.renwu_peiyang import CharacterCultivationConflictError, CharacterCultivationFeatureError


COVERS = ('game/core/trade/', 'game/core/gift/', 'game/core/character/', 'game/core/database/', 'game/core/asset/', 'game/core/transaction_log/')


ALWAYS = False


async def _create(core, label, xy=(60, 30)):
    suffix = uuid.uuid4().hex[:10]
    uid = "trade-boundary-" + suffix
    name = label + "".join(chr(ord("甲") + int(c, 16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(uid, "create-" + uid, name, "男", xy, ""))
    return uid, name


async def _spare_weapon(core, uid):
    uids, mutation, _ = await core.character.plan_weapon_batch(uid, (("710001", "法宝", 7),))
    await core.database.commit(TransactionCommand(uid, "spare", "判据准备", (mutation,), {}))
    return uids[0]


async def _states(core, *users):
    return tuple([await core.database.list_for_user(uid) for uid in users])


def _fail_last(core, monkeypatch, business):
    commit = core.database.commit
    attempts = []
    async def failing(command):
        if command.business_type == business:
            attempts.append(command)
            if len(attempts) == 1:
                command = replace(command, operations=(*command.operations,
                    StateMutation(command.game_user_id, "trade_probe", "missing", {}, 999)))
        return await commit(command)
    monkeypatch.setattr(core.database, "commit", failing)
    return attempts


def test_last_weapon_is_rejected_before_either_side_changes(services):
    async def run():
        core = services.core
        sender, _ = await _create(core, "保留")
        target, target_name = await _create(core, "保底")
        uid = (await core.character.profile(sender)).weapon.uid
        before = await _states(core, sender, target)
        with pytest.raises(CharacterStateError, match="保留1把"):
            await core.character.plan_weapon_transfer(sender, target, weapon_uid=uid)
        with pytest.raises(CharacterCultivationFeatureError, match="保留1把"):
            await services.features.renwu_peiyang.gift_weapon(sender, "last", target_name, uid)
        assert await _states(core, sender, target) == before
        assert (await core.character.profile(sender)).weapon.uid == uid
        assert await core.database.committed_transaction(sender, "last") is None
    asyncio.run(run())


@pytest.mark.parametrize("operation", ["购买", "赠灵石", "赠物品", "赠武器"])
def test_final_write_conflict_rolls_back_and_retry_delivers_once(services, monkeypatch, operation):
    async def run():
        core = services.core
        sender, _ = await _create(core, "回滚")
        target, target_name = await _create(core, "目标")
        if operation == "赠物品":
            plan = await core.asset.plan_inventory_changes(sender, (InventoryAdjustment("210001", "01", 10),))
            await core.database.commit(TransactionCommand(sender, "grant", "判据准备", plan.operations, {}))
        if operation == "购买":
            command = TradePurchaseCommand(sender, "attempt", "赤手空拳", "01", 2)
            business, error = "购买商品", TradeConflictError
            async def perform(): return await core.trade.purchase(command)
        elif operation == "赠武器":
            await _spare_weapon(core, sender)
            profile = await core.character.profile(sender)
            business, error = "赠送武器", CharacterCultivationConflictError
            async def perform():
                return await services.features.renwu_peiyang.gift_weapon(sender, "attempt", target_name, profile.weapon.uid)
        else:
            command = (GiftSendCommand(sender, target, "attempt", spirit_stones=7) if operation == "赠灵石"
                       else GiftSendCommand(sender, target, "attempt", item_id="210001", grade_id="01", quantity=7))
            business, error = "玩家赠送", GiftError
            async def perform(): return await core.gift.send(command)
        attempts = _fail_last(core, monkeypatch, business)
        before = await _states(core, sender, target)
        with pytest.raises(error): await perform()
        assert await _states(core, sender, target) == before
        assert await core.database.committed_transaction(sender, "attempt") is None
        result = await perform()
        assert not result.replayed and len(attempts) == 2
        after = await _states(core, sender, target)
        assert after != before
        assert (await perform()).replayed
        assert await _states(core, sender, target) == after
    asyncio.run(run())


@pytest.mark.parametrize("operation", ['购买'])
def test_overlapping_same_request_never_delivers_twice(services, monkeypatch, operation):
    async def run():
        core = services.core
        sender, _ = await _create(core, "同时")
        target, target_name = await _create(core, "并行")
        if operation == "赠物品":
            plan = await core.asset.plan_inventory_changes(sender, (InventoryAdjustment("210001", "01", 10),))
            await core.database.commit(TransactionCommand(sender, "grant", "判据准备", plan.operations, {}))
        if operation == "购买":
            business, error = "购买商品", TradeConflictError
            command = TradePurchaseCommand(sender, "overlap", "赤手空拳", "01", 2)
            async def perform(): return await core.trade.purchase(command)
        elif operation == "赠武器":
            uid = await _spare_weapon(core, sender)
            business, error = "赠送武器", CharacterCultivationConflictError
            async def perform():
                return await services.features.renwu_peiyang.gift_weapon(sender, "overlap", target_name, uid)
        else:
            business, error = "玩家赠送", GiftError
            command = (GiftSendCommand(sender, target, "overlap", spirit_stones=7) if operation == "赠灵石"
                       else GiftSendCommand(sender, target, "overlap", item_id="210001", grade_id="01", quantity=7))
            async def perform(): return await core.gift.send(command)
        original = core.database.commit
        gate = asyncio.Event()
        calls = 0
        async def overlapping(command):
            nonlocal calls
            if command.business_type == business:
                calls += 1
                if calls == 2: gate.set()
                await gate.wait()
            return await original(command)
        monkeypatch.setattr(core.database, "commit", overlapping)
        before = (await core.character.profile(sender)).spirit_stones
        results = await asyncio.wait_for(asyncio.gather(perform(), perform(), return_exceptions=True), 15)
        assert any(not isinstance(r, Exception) and not r.replayed for r in results)
        assert all(not isinstance(r, Exception) or isinstance(r, error) for r in results), results
        saved = await _states(core, sender, target)
        assert (await perform()).replayed
        assert await _states(core, sender, target) == saved
        if operation == "购买":
            result = next(r for r in results if not isinstance(r, Exception))
            assert len((await core.character.profile(sender)).weapons) == 3
            assert (await core.character.profile(sender)).spirit_stones == before - result.total_price
        elif operation == "赠灵石":
            assert (await core.character.profile(sender)).spirit_stones == before - 7
        elif operation == "赠物品":
            assert sum(s.quantity for s in await core.asset.inventory_stacks(target, "210001")) == 7
        else:
            assert len((await core.character.profile(target)).weapons) == 2
    asyncio.run(run())


def test_request_fact_and_assets_are_atomic_across_failure_and_restart(tmp_path, monkeypatch):
    from game.core.database.storage import SQLiteStateStore
    from game.core.database import StateAddress
    from game.core import transaction_log
    from game.core.database import storage
    store = SQLiteStateStore(tmp_path / "atomic.db")
    store.initialize()
    command = TransactionCommand("atomic", "same", "原子提交",
        (StateMutation("atomic", "audit", "main", {"count": 1}, 0),), {"count": 1})
    original = storage._write_request_on
    def fail_request(*args):
        raise OSError("请求事实写入失败")
    monkeypatch.setattr(storage, "_write_request_on", fail_request)
    with pytest.raises(OSError):
        store.commit(command)
    assert store.get(StateAddress("atomic", "audit", "main")) is None
    assert store.committed_transaction("atomic", "same") is None
    monkeypatch.setattr(storage, "_write_request_on", original)
    def fail_log(*args):
        raise OSError("展示流水失败")
    monkeypatch.setattr(transaction_log, "write_record", fail_log)
    assert not store.commit(command).replayed
    reopened = SQLiteStateStore(tmp_path / "atomic.db")
    reopened.initialize()
    assert reopened.commit(command).replayed
    assert reopened.get(StateAddress("atomic", "audit", "main")).value["count"] == 1
    assert reopened.committed_transaction("atomic", "same").payload["count"] == 1


def test_request_retention_is_latest_hundred_per_owner(tmp_path, monkeypatch):
    from game.core.database.storage import SQLiteStateStore
    from game.core import transaction_log
    monkeypatch.setattr(transaction_log, "write_record", lambda *args: None)
    store = SQLiteStateStore(tmp_path / "retention.db")
    store.initialize()
    for owner, count in (("one", 101), ("two", 1)):
        for i in range(count):
            store.commit(TransactionCommand(owner, str(i), "保留边界",
                (StateMutation(owner, "audit", "main", {"i": i}, i),), {"i": i}))
    reopened = SQLiteStateStore(tmp_path / "retention.db")
    reopened.initialize()
    assert reopened.committed_transaction("one", "0") is None
    assert reopened.committed_transaction("one", "1") is not None
    assert reopened.committed_transaction("one", "100") is not None
    assert reopened.committed_transaction("two", "0") is not None
