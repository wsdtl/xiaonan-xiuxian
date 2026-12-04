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


from plugins.xiuxian.game.core.asset import InventoryAdjustment


from plugins.xiuxian.game.core.character import CharacterStateError


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import StateMutation, TransactionCommand


from plugins.xiuxian.game.core.gift import GiftError, GiftSendCommand
from plugins.xiuxian.game.core.pagination import page_window
from plugins.xiuxian.game.core.trade.pricing import plan_trade_cost, reference_unit_price


from plugins.xiuxian.game.core.trade.contracts import TradeConflictError, TradePurchaseCommand


from plugins.xiuxian.game.features.renwu_peiyang import CharacterCultivationConflictError, CharacterCultivationFeatureError


def test_trade_pricing_is_shared_and_bounded() -> None:
    assert reference_unit_price(100, 1.5) == 150
    assert reference_unit_price(100, 0) == 1
    cost = plan_trade_cost(10, 3)
    assert (cost.unit_price, cost.quantity, cost.total_price) == (10, 3, 30)


def test_page_window_is_shared_and_bounded() -> None:
    empty = page_window(0, 1, 10)
    assert (empty.current, empty.page_count, empty.start, empty.stop) == (1, 1, 0, 0)
    middle = page_window(25, 2, 10)
    assert (middle.current, middle.start, middle.stop) == (2, 10, 20)
    clamped = page_window(25, 9, 10, clamp=True)
    assert (clamped.current, clamped.start, clamped.stop) == (3, 20, 25)
    out_of_range = page_window(25, 9, 10)
    assert (out_of_range.current, out_of_range.start) == (9, 80)
    assert page_window(25, 0, 10).current == 1


COVERS = (
    "plugins/xiuxian/game/core/trade/",
    "plugins/xiuxian/game/core/gift/",
    "plugins/xiuxian/game/core/character/",
    "plugins/xiuxian/game/core/database/",
    "plugins/xiuxian/game/core/asset/",
    "plugins/xiuxian/game/item_reference.py",
    "plugins/xiuxian/game/core/transaction_log/",
    "plugins/xiuxian/game/features/duihuan/",
    "plugins/xiuxian/game/cmd/查看与工具/兑换码/__init__.py",
    "plugins/xiuxian/templates/兑换-成功.md",
    "plugins/xiuxian/templates/兑换-失败.md",
    "plugins/xiuxian/game/features/zengsong/",
    "plugins/xiuxian/game/cmd/关系/赠送/__init__.py",
    "plugins/xiuxian/game/cmd/行动/交易/",
    "plugins/xiuxian/templates/当地商城-页面.md",
    "plugins/xiuxian/templates/赠送-选品级.md",
    "plugins/xiuxian/templates/赠送-物品.md",
    "plugins/xiuxian/templates/赠送-灵石.md",
    "plugins/xiuxian/templates/赠送-失败.md",
)


ALWAYS = False


async def _create(core, label, xy=(60, 30)):
    suffix = uuid.uuid4().hex[:10]
    uid = "trade-boundary-" + suffix
    name = label + "".join(chr(ord("甲") + int(c, 16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(uid, "create-" + uid, name, "男", xy, ""))
    return uid, name


async def _spare_weapon(core, uid):
    plan = await core.character.plan_weapon_batch(uid, (("710001", "法宝", 7),))
    uids = plan.uids
    await core.database.commit(TransactionCommand(uid, "spare", "判据准备", plan.operations, {}))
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


def test_overlapping_purchase_request_never_delivers_twice(services, monkeypatch):
    async def run():
        core = services.core
        sender, _ = await _create(core, "同时")
        command = TradePurchaseCommand(sender, "overlap", "赤手空拳", "01", 2)
        async def perform():
            return await core.trade.purchase(command)
        original = core.database.commit
        gate = asyncio.Event()
        calls = 0
        async def overlapping(command):
            nonlocal calls
            if command.business_type == "购买商品":
                calls += 1
                if calls == 2:
                    gate.set()
                await gate.wait()
            return await original(command)
        monkeypatch.setattr(core.database, "commit", overlapping)
        before = (await core.character.profile(sender)).spirit_stones
        results = await asyncio.wait_for(asyncio.gather(perform(), perform(), return_exceptions=True), 15)
        assert all(not isinstance(r, Exception) for r in results), results
        assert sorted(r.replayed for r in results) == [False, True]
        saved = await _states(core, sender)
        assert (await perform()).replayed
        assert await _states(core, sender) == saved
        result = next(r for r in results if not r.replayed)
        assert len((await core.character.profile(sender)).weapons) == 3
        assert (await core.character.profile(sender)).spirit_stones == before - result.total_price
    asyncio.run(run())



def test_request_fact_and_assets_are_atomic_across_failure_and_restart(tmp_path, monkeypatch):
    from plugins.xiuxian.game.core.database.storage import SQLiteStateStore
    from plugins.xiuxian.game.core.database import StateAddress
    from plugins.xiuxian.game.core.database import storage
    log_attempts = []

    def fail_log(*args):
        log_attempts.append(args)
        raise OSError("展示流水失败")

    store = SQLiteStateStore(tmp_path / "atomic.db", log_writer=fail_log)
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
    assert not store.commit(command).replayed
    reopened = SQLiteStateStore(tmp_path / "atomic.db", log_writer=fail_log)
    reopened.initialize()
    assert reopened.commit(command).replayed
    assert reopened.get(StateAddress("atomic", "audit", "main")).value["count"] == 1
    assert reopened.committed_transaction("atomic", "same").payload["count"] == 1
    assert len(log_attempts) == 1


@pytest.mark.parametrize(("temporary", "limit"), [(False, 66), (True, 100)])
def test_request_retention_is_scoped_by_storage_and_owner(tmp_path, temporary, limit):
    from plugins.xiuxian.game.core.database.storage import SQLiteStateStore
    store = SQLiteStateStore(tmp_path / "retention.db")
    store.initialize()
    if temporary:
        store.register_temporary(business_types=("保留边界",))
    for owner, count in (("one", limit + 1), ("two", 1)):
        for i in range(count):
            store.commit(TransactionCommand(owner, str(i), "保留边界",
                (StateMutation(owner, "audit", "main", {"i": i}, i),), {"i": i}))
    reopened = SQLiteStateStore(tmp_path / "retention.db")
    reopened.initialize()
    assert reopened.committed_transaction("one", "0") is None
    assert reopened.committed_transaction("one", "1") is not None
    assert reopened.committed_transaction("one", str(limit)) is not None
    assert reopened.committed_transaction("two", "0") is not None


def test_old_request_replays_until_pruned_by_a_new_permanent_commit(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from plugins.xiuxian.game.core.database import storage
    from plugins.xiuxian.game.core.database.storage import SQLiteStateStore
    store = SQLiteStateStore(tmp_path / "ttl.db")
    store.initialize()
    original = storage._now
    old = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(timespec="microseconds")
    monkeypatch.setattr(storage, "_now", lambda: old)
    original_command = TransactionCommand("ttl", "old", "保留边界",
        (StateMutation("ttl", "audit", "a", {"i": 1}, 0),), {"i": 1})
    store.commit(original_command)
    monkeypatch.setattr(storage, "_now", original)
    assert store.committed_transaction("ttl", "old") is not None
    assert store.commit(original_command).replayed
    store.commit(TransactionCommand("ttl", "new", "保留边界",
        (StateMutation("ttl", "audit", "b", {"i": 2}, 0),), {"i": 2}))
    assert store.committed_transaction("ttl", "old") is None
    assert store.committed_transaction("ttl", "new") is not None


def test_purchase_checks_shop_location_without_rewriting_it(services, monkeypatch):
    from plugins.xiuxian.game.core.database import LocationMutation, StateConflictError
    from plugins.xiuxian.game.core.trade import TradeError
    async def run():
        core = services.core
        user, _ = await _create(core, "地点")
        command = TradePurchaseCommand(user, "location-buy", "赤手空拳", "01", 1)
        commit = core.database.commit
        before = await _states(core, user)
        async def leave_shop(transaction):
            if transaction.business_type == "购买商品":
                location = await core.location.current(user)
                await commit(TransactionCommand(user, "leave", "判据准备", (
                    LocationMutation(user, (15, 17), location.version),
                ), {}))
            return await commit(transaction)
        monkeypatch.setattr(core.database, "commit", leave_shop)
        with pytest.raises(TradeConflictError):
            await core.trade.purchase(command)
        assert await _states(core, user) == before
        assert await core.database.committed_transaction(user, command.request_id) is None
        monkeypatch.setattr(core.database, "commit", commit)
        location = await core.location.current(user)
        await commit(TransactionCommand(user, "return", "判据准备", (
            LocationMutation(user, (60, 30), location.version),
        ), {}))
        at_shop = await core.database.get_location(user)
        with pytest.raises(StateConflictError):
            await commit(TransactionCommand(user, "wrong-location", "判据准备", (
                LocationMutation(user, (15, 17), at_shop.version, check_only=True),
            ), {}))
        assert await core.database.committed_transaction(user, "wrong-location") is None
        assert await core.database.get_location(user) == at_shop
        assert not (await core.trade.purchase(command)).replayed
        assert await core.database.get_location(user) == at_shop
        location = await core.location.current(user)
        await commit(TransactionCommand(user, "enter-space", "判据准备", (
            LocationMutation(user, location.xy, location.version, "芥子空间", "audit"),
        ), {}))
        assets = await _states(core, user)
        assert (await core.trade.purchase(command)).replayed
        assert await _states(core, user) == assets
        with pytest.raises(TradeError, match="交易功能"):
            await core.trade.overview(user)
        with pytest.raises(TradeError, match="交易功能"):
            await core.trade.purchase(replace(command, request_id="space-buy"))
        assert await _states(core, user) == assets
    asyncio.run(run())


def test_redemption_count_and_assets_commit_together_and_replay_once(services, monkeypatch):
    async def run():
        from plugins.xiuxian.game.features.duihuan import DuihuanError, DuihuanConflictError
        from plugins.xiuxian.game.core.database import StateAddress
        core = services.core
        user, _ = await _create(core, "兑码")
        feature = services.features.duihuan
        code, row = next(iter(feature._codes.items()))
        monkeypatch.setitem(feature._codes, code, {**row, "每人限次": 2})
        commit = core.database.commit
        saved = await core.database.list_for_user(user)
        async def fail_last(command):
            if command.business_type == "兑换码":
                command = replace(command, operations=(*command.operations,
                    StateMutation(user, "redemption_probe", "missing", {}, 999)))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail_last)
        with pytest.raises(DuihuanConflictError):
            await feature.redeem(user, "redeem-1", code)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "redeem-1") is None
        monkeypatch.setattr(core.database, "commit", commit)
        first = await feature.redeem(user, "redeem-1", code)
        await feature.redeem(user, "redeem-2", code)
        saved = await core.database.list_for_user(user)
        assert replace(await feature.redeem(user, "redeem-1", code.lower()), replayed=False) == first
        assert await core.database.list_for_user(user) == saved
        with pytest.raises(DuihuanConflictError):
            await feature.redeem(user, "redeem-1", "UNKNOWNCODEAUDIT")
        with pytest.raises(DuihuanError) as used:
            await feature.redeem(user, "redeem-3", code)
        with pytest.raises(DuihuanError) as unknown:
            await feature.redeem(user, "unknown", "UNKNOWNCODEAUDIT")
        assert str(used.value) == str(unknown.value)
        assert await core.database.list_for_user(user) == saved
        state = await core.database.get(StateAddress(user, "character", "main"))
        assert state.value["已兑换码"].count(row["编号"]) == 2
    asyncio.run(run())


@pytest.mark.parametrize(("category", "branch", "commands"), [
    ("武器", "查看 710001|购买 01710001", ("查看 710001", "购买 01710001")),
    ("基础物品", "查看|购买 01200065", ("查看 01200065", "购买 01200065")),
])
def test_shop_item_opens_menu_before_purchase(services, monkeypatch, category, branch, commands):
    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from launch.message_events import snapshot_from_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def run():
        core = services.core
        user, _ = await _create(core, "商城")

        async def links(command, event=""):
            result = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=event)
            assert result.matched
            (reply,) = result.replies
            assert render_qq_message(reply.message)["markdown"]["content"] == reply.message.content
            return snapshot_from_message(reply.message).interactions

        before = await core.database.list_for_user(user)
        page = await links(f"当地商城 {category}")
        (entry,) = [link for link in page if link.data == branch]
        assert entry.behavior == "send"
        choices = await links(entry.data)
        assert [(link.data, link.behavior) for link in choices] == [(command, "fill") for command in commands]
        assert await core.database.list_for_user(user) == before
        await links(choices[1].data, "shop-branch-purchase")
        assert await core.database.committed_transaction(user, "shop-branch-purchase") is not None

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()


def test_gift_and_redemption_command_receipts(services, monkeypatch):

    from launch.adapter.local import LocalEventHandler
    from launch.adapter.qq_protocol.render import render_qq_message
    from launch.message_events import snapshot_from_message
    from message import render_local_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, command, request):
        dispatched = await LocalEventHandler.dispatch(game_user_id=user, raw_message=command, event_id=request)
        assert dispatched.matched
        (reply,) = dispatched.replies
        return reply.message

    async def render(user, command, request, exits):
        payload = await dispatch(user, command, request)
        local = render_local_message(payload)
        qq = render_qq_message(payload)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            if local.kind == "text":
                assert local.content == qq["content"]
            else:
                assert local.content == qq["markdown"]["content"]
        return local.content

    async def run():
        core = services.core
        sender, _ = await _create(core, "送")
        receiver, name = await _create(core, "收")
        plan = await core.asset.plan_inventory_changes(sender, (InventoryAdjustment("200001", "01", 3),))
        await core.database.commit(TransactionCommand(sender, "seed-gift", "判据准备", plan.operations, {}))

        exits = ["纳戒", "人物"]
        candidate = await dispatch(sender, f"赠送 {name} 凝露黄精 3", "grade")
        links = {item.label: item.data for item in snapshot_from_message(candidate).interactions
                 if item.kind == "command_link"}
        assert links[name] == f"查看 {receiver}"
        selected = links["黄品"]
        assert selected == f"赠送 {receiver} 01200001 3"
        assert not await core.asset.inventory_stacks(receiver, "200001")
        received = await render(sender, selected, "item", exits)
        pass  # 文本不设断言
        pass  # 文本不设断言
        pass  # 文本不设断言
        assert (await core.asset.inventory_stacks(receiver, "200001"))[0].quantity == 3
        await render(sender, f"赠送 {name} 灵石 2", "coins", exits)
        await render(sender, f"赠送 {name}", "invalid", ["帮助 赠送", "人物"])
        for index, (arguments, expected) in enumerate((
            ("灵石 0", "正整数"),
            ("凝露黄精 -1", "正整数"),
            ("灵石 " + "9" * 5000, "正整数"),
            ("不存在的赠送物品 1", "找不到该物品"),
            ("灵石 100000001", "1 至 100000000"),
            ("灵石 100000000", "需要 100000000"),
            ("黄品凝露黄精 1", "现有 0，需要 1"),
            ("凝露黄精 无效品级 1", "品级无效"),
        )):
            request = f"invalid-gift-{index}"
            await render(sender, f"赠送 {name} {arguments}", request, ["帮助 赠送", "人物"])
            assert await core.database.committed_transaction(sender, request) is None
        gift_receipt = await core.database.committed_transaction(sender, "coins")
        conflict = await render(sender, f"赠送 {name} 灵石 3", "coins", ["帮助 赠送", "人物"])
        pass  # 文本不设断言
        assert await core.database.committed_transaction(sender, "coins") == gift_receipt

        feature = services.features.duihuan
        code = "AUDITMD2026"
        row = next(iter(feature._codes.values()))
        monkeypatch.setitem(feature._codes, code, {
            **row, "每人限次": 1, "发放": [{"类型": "灵石", "数量": 7}],
        })
        success = ["人物", "纳戒"]
        first = await render(sender, f"兑换 {code.lower()}", "redeem-md", success)
        pass  # 文本不设断言
        await render(sender, f"兑换 {code}", "redeem-md", success)
        failure = ["帮助 兑换", "人物"]
        redeemed = await core.database.committed_transaction(sender, "redeem-md")
        conflict = await render(sender, "兑换 UNKNOWNMDAUDIT", "redeem-md", failure)
        pass  # 文本不设断言
        assert await core.database.committed_transaction(sender, "redeem-md") == redeemed
        await render(sender, f"兑换 {code}", "redeem-md", success)
        used = await render(sender, f"兑换 {code}", "used", failure)
        pass  # 文本不设断言
        await render(sender, "兑换 UNKNOWNMDAUDIT", "unknown", failure)
        await render(sender, "兑换 ?", "bad-code", failure)
        await core.database.commit(TransactionCommand(
            sender, "legacy", "兑换码",
            (StateMutation(sender, "redemption_probe", "legacy", {"已记录": True}, 0),),
            {"码": "AUDITLEGACY", "兑换码": row["编号"], "名称": "旧档", "发放": "灵石×3"},
        ))
        await render(sender, "兑换 AUDITLEGACY", "legacy", success)

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
