"""判据 交易-103｜物资事务边界

域：交易 / 赠送 / 武器转赠
规则来源：购买与转赠同事务交割；请求重放不重复扣除或交付。
判什么：批量武器、普通物品与灵石交割、请求冲突、末条写入失败回滚及重试、武器转赠回放。
不判什么：不判定价平衡、炼制或多进程竞争性能。
覆盖：见 COVERS。
反例：两把武器重复写同一状态；换目标的赠送请求回放成功；武器转出后重发却报不存在。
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
from game.core.location.contracts import LocationMoveCommand
from game.core.trade.contracts import TradeConflictError, TradeError, TradePurchaseCommand
from game.features.renwu_peiyang import CharacterCultivationConflictError, CharacterCultivationFeatureError

COVERS = ("game/core/trade/", "game/core/gift/", "game/core/character/", "data/角色/规则/主体/人物.json",
          "game/features/renwu_peiyang/", "game/cmd/修行/人物培养/",
          "data/玩法/行动/交易/", "data/玩法/关系/赠送/")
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


@pytest.mark.parametrize("quantity", [2, 50])
def test_batch_weapon_purchase_is_one_delivery_and_replays(services, quantity):
    async def run():
        core = services.core
        uid, _ = await _create(core, "购买")
        before = await core.character.profile(uid)
        command = TradePurchaseCommand(uid, "purchase", "赤手空拳", "01", quantity)
        result = await core.trade.purchase(command)
        after = await core.character.profile(uid)
        assert len(after.weapons) == len(before.weapons) + quantity
        assert len({w.uid for w in after.weapons}) == len(after.weapons)
        assert after.weapon.uid == before.weapon.uid
        assert result.delivery_before == len(before.weapons)
        assert result.delivery_after == len(after.weapons)
        assert before.spirit_stones - after.spirit_stones == result.total_price == result.product.unit_price * quantity
        saved = await _states(core, uid)
        replay = await core.trade.purchase(command)
        assert replay.replayed and replace(replay, replayed=False) == result
        assert await _states(core, uid) == saved
        for changed in (replace(command, quantity=1), replace(command, identifier="710001"), replace(command, grade_id="02")):
            with pytest.raises(TradeConflictError):
                await core.trade.purchase(changed)
        assert await _states(core, uid) == saved
    asyncio.run(run())


@pytest.mark.parametrize("kind", ["灵石", "物品"])
def test_gift_replay_rejects_changed_intent_and_preserves_both_sides(services, kind):
    async def run():
        core = services.core
        sender, _ = await _create(core, "赠送")
        target, _ = await _create(core, "接收", (15, 17))
        if kind == "物品":
            plan = await core.asset.plan_inventory_changes(sender, (InventoryAdjustment("210001", "01", 10),))
            await core.database.commit(TransactionCommand(sender, "grant", "判据准备", plan.operations, {}))
        command = (GiftSendCommand(sender, target, "gift", spirit_stones=7) if kind == "灵石"
                   else GiftSendCommand(sender, target, "gift", item_id="210001", grade_id="01", quantity=7))
        before = await _states(core, sender, target)
        balances = [(await core.character.profile(user)).spirit_stones for user in (sender, target)]
        result = await core.gift.send(command)
        if kind == "灵石":
            assert (await core.character.profile(sender)).spirit_stones == balances[0] - 7
            assert (await core.character.profile(target)).spirit_stones == balances[1] + 7
        else:
            assert sum(s.quantity for s in await core.asset.inventory_stacks(sender, "210001")) == 3
            assert sum(s.quantity for s in await core.asset.inventory_stacks(target, "210001")) == 7
        saved = await _states(core, sender, target)
        assert saved != before
        replay = await core.gift.send(command)
        assert replay.replayed and replace(replay, replayed=False) == result
        changes = [replace(command, target_user_id="another-user")]
        changes.append(replace(command, spirit_stones=8) if kind == "灵石" else replace(command, quantity=8))
        if kind == "物品":
            changes.extend((replace(command, item_id="210002"), replace(command, grade_id="02")))
        for changed in changes:
            with pytest.raises(GiftError):
                await core.gift.send(changed)
        assert await _states(core, sender, target) == saved
    asyncio.run(run())


def test_ordinary_purchase_receipt_and_replay_match_inventory(services):
    async def run():
        core = services.core
        user, _ = await _create(core, "灵植")
        category = next(row.category for row in (await core.trade.overview(user)).categories if row.category != "武器")
        product = (await core.trade.page(user, category)).products[0]
        before_count = sum(s.quantity for s in await core.asset.inventory_stacks(user, product.content_id)
                           if s.grade.grade_id == product.grade_id)
        before_money = (await core.character.profile(user)).spirit_stones
        command = TradePurchaseCommand(user, "herb", product.content_id, product.grade_id, 3)
        result = await core.trade.purchase(command)
        assert result.delivery_before == before_count
        assert result.delivery_after == before_count + 3
        assert result.product.delivery == "纳戒"
        assert sum(s.quantity for s in await core.asset.inventory_stacks(user, product.content_id)
                   if s.grade.grade_id == product.grade_id) == result.delivery_after
        assert (await core.character.profile(user)).spirit_stones == before_money - result.total_price
        assert replace(await core.trade.purchase(command), replayed=False) == result
    asyncio.run(run())


def test_bad_quantities_insufficient_assets_and_wrong_business_do_not_write(services):
    async def run():
        core = services.core
        sender, sender_name = await _create(core, "守卫")
        target, target_name = await _create(core, "守界")
        before = await _states(core, sender, target)
        for quantity in (0, -1, True, 1.5, "2", 51):
            with pytest.raises(TradeError):
                await core.trade.purchase(TradePurchaseCommand(sender, "invalid-buy", "赤手空拳", "01", quantity))
        for quantity in (0, -1, True, 1.5, "2", 100000001):
            with pytest.raises(GiftError):
                await core.gift.send(GiftSendCommand(sender, target, "invalid-gift", item_id="210001", grade_id="01", quantity=quantity))
        for quantity in (-1, True, 1.5, "2", 100000001):
            with pytest.raises(GiftError):
                await core.gift.send(GiftSendCommand(sender, target, "invalid-stones", spirit_stones=quantity))
        for command in (GiftSendCommand(sender, sender, "self", spirit_stones=1),
                        GiftSendCommand(sender, target, "short-item", item_id="210001", grade_id="01", quantity=1),
                        GiftSendCommand(sender, target, "short-money", spirit_stones=99999999),
                        GiftSendCommand(sender, target, "bad-grade", item_id="210001", grade_id="not-grade", quantity=1),
                        GiftSendCommand(sender, target, "bad-item", item_id="missing", grade_id="01", quantity=1),
                        GiftSendCommand(sender, target, "mixed", spirit_stones=1, quantity=1)):
            with pytest.raises(GiftError): await core.gift.send(command)
        request = "create-" + sender
        with pytest.raises(TradeConflictError):
            await core.trade.purchase(TradePurchaseCommand(sender, request, "赤手空拳", "01"))
        with pytest.raises(GiftError):
            await core.gift.send(GiftSendCommand(sender, target, request, spirit_stones=1))
        with pytest.raises(CharacterCultivationConflictError):
            await services.features.renwu_peiyang.gift_weapon(sender, request, target_name, "710001")
        with pytest.raises(CharacterCultivationFeatureError):
            await services.features.renwu_peiyang.gift_weapon(sender, "self-weapon", sender_name, "710001")
        assert await _states(core, sender, target) == before
    asyncio.run(run())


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


def test_ordinary_purchase_failure_rolls_back_money_and_inventory(services, monkeypatch):
    async def run():
        core = services.core
        user, _ = await _create(core, "草木")
        category = next(row.category for row in (await core.trade.overview(user)).categories if row.category != "武器")
        product = (await core.trade.page(user, category)).products[0]
        command = TradePurchaseCommand(user, "herb-conflict", product.content_id, product.grade_id, 3)
        _fail_last(core, monkeypatch, "购买商品")
        before = await _states(core, user)
        with pytest.raises(TradeConflictError): await core.trade.purchase(command)
        assert await _states(core, user) == before
        assert not (await core.trade.purchase(command)).replayed
        saved = await _states(core, user)
        assert (await core.trade.purchase(command)).replayed
        assert await _states(core, user) == saved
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


def test_weapon_gift_replays_after_transfer_and_rejects_changed_target(services):
    async def run():
        core = services.core
        sender, _ = await _create(core, "武器")
        target, target_name = await _create(core, "受赠")
        uid = await _spare_weapon(core, sender)
        equip = await core.character.plan_weapon_equip(sender, weapon_uid=uid)
        await core.database.commit(TransactionCommand(sender, "equip", "判据准备", (equip,), {}))
        original = next(row for row in await core.character.weapon_instances(sender) if row["唯一编号"] == uid)
        feature = services.features.renwu_peiyang
        first = await feature.gift_weapon(sender, "weapon-gift", target_name, uid)
        assert not first.replayed
        assert original in await core.character.weapon_instances(target)
        assert uid not in {w.uid for w in (await core.character.profile(sender)).weapons}
        saved = await _states(core, sender, target)
        assert (await feature.gift_weapon(sender, "weapon-gift", target_name, uid)).replayed
        with pytest.raises(CharacterCultivationConflictError):
            await feature.gift_weapon(sender, "weapon-gift", "其他名字", uid)
        assert await _states(core, sender, target) == saved
    asyncio.run(run())


@pytest.mark.parametrize("operation", ["购买", "赠灵石", "赠物品", "赠武器"])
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


def test_legacy_weapon_receipt_replays_without_searching_sender_inventory(services):
    async def run():
        core = services.core
        sender, _ = await _create(core, "旧报")
        target, target_name = await _create(core, "旧受")
        uid = await _spare_weapon(core, sender)
        left, right = await core.character.plan_weapon_transfer(sender, target, weapon_uid=uid)
        await core.database.commit(TransactionCommand(sender, "legacy", "赠送武器", (left, right),
            {"目标": target, "武器": uid, "编号": "710001"}))
        saved = await _states(core, sender, target)
        result = await services.features.renwu_peiyang.gift_weapon(sender, "legacy", target_name, uid)
        assert result.replayed and result.weapon_uid == uid
        assert await _states(core, sender, target) == saved
    asyncio.run(run())


def test_gift_cannot_create_inventory_for_a_nonexistent_character(services):
    async def run():
        core = services.core
        sender, _ = await _create(core, "未建")
        plan = await core.asset.plan_inventory_changes(sender, (InventoryAdjustment("210001", "01", 10),))
        await core.database.commit(TransactionCommand(sender, "grant", "判据准备", plan.operations, {}))
        before = await _states(core, sender, "missing-target")
        for command in (GiftSendCommand(sender, "missing-target", "missing-item", item_id="210001", grade_id="01", quantity=1),
                        GiftSendCommand(sender, "missing-target", "missing-money", spirit_stones=1)):
            with pytest.raises(GiftError): await core.gift.send(command)
        assert await _states(core, sender, "missing-target") == before
    asyncio.run(run())


def test_purchase_replay_survives_leaving_shop_and_empty_balance_is_safe(services):
    async def run():
        core = services.core
        user, _ = await _create(core, "旧单")
        command = TradePurchaseCommand(user, "before-move", "710001", "01")
        first = await core.trade.purchase(command)
        await core.location.move(LocationMoveCommand(user, "move-away", (60, 30), (1, 1)))
        before = await _states(core, user)
        assert (await core.trade.purchase(command)).replayed
        with pytest.raises(TradeError, match="交易功能"):
            await core.trade.purchase(replace(command, request_id="new-place"))
        assert await _states(core, user) == before
        await core.location.move(LocationMoveCommand(user, "move-back", (1, 1), (60, 30)))
        balance = (await core.character.profile(user)).spirit_stones
        plan = await core.character.plan_spirit_stone_change(user, delta=-balance)
        await core.database.commit(TransactionCommand(user, "empty-money", "判据准备", plan.operations, {}))
        before = await _states(core, user)
        with pytest.raises(TradeError, match="灵石不足"):
            await core.trade.purchase(replace(command, request_id="no-money"))
        assert await _states(core, user) == before
    asyncio.run(run())
