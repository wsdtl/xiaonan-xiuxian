"""判据 角色-159｜生育求子传位边界

域：角色 / 生育 / 求子 / 族谱
规则来源：孩子归发起方、扣丹与胎次及族谱同事务、传位换壳不换人。
判什么：请求唯一性、同意拒绝与失效互斥、认领失败恢复；生育和传位的交割、回放及竞争。
不判什么：不涉及绘图、玩家存档或 DNA 的概率平衡。
覆盖：见 COVERS。
反例：结算失败但请求已处理；女性人物被当父亲；两次生育只记一胎。
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import time

import pytest

from game.features.hunpei.store import BirthRequestStore, PENDING, REFUSED, DONE, PROCESSING

COVERS = ("game/features/hunpei/", "game/features/xuemai/", "game/core/bloodline/",
          "game/core/character/", "game/core/location/", "game/cmd/特殊地点/妇产科医院/",
          "game/cmd/修行/血脉/", "data/玩法/特殊地点/妇产科医院/", "data/玩法/修行/血脉/",
          "game/app.py", "game/core/asset/", "game/core/alchemy/", "game/core/database/",
          "game/features/chakan_wupin/", "game/features/duihuan/", "game/features/tongquetai/")
ALWAYS = False


def _store(path):
    store = BirthRequestStore(path)
    store.initialize()
    return store


def _request(store, request_id="request", asker="asker", *, now=None):
    return store.create(request_id=request_id, asker_id=asker, asker_name="求方",
        target_game_user_id="target", target_name="对方", seconds=600, now=now)


def test_request_creation_is_unique_across_store_instances(tmp_path):
    path = tmp_path / "runtime.db"
    stores = (_store(path), _store(path))
    def create(index):
        try:
            _request(stores[index], f"request-{index}")
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(create, (0, 1))) == [False, True]


def test_claim_refusal_and_other_acceptance_are_mutually_exclusive(tmp_path):
    path = tmp_path / "runtime.db"
    first = _store(path); second = _store(path)
    _request(first)
    token = first.claim("request")
    assert token and first.owns_claim("request", token)
    assert second.claim("request") is None
    assert not second.mark("request", REFUSED)
    with pytest.raises(ValueError):
        _request(second, "next")
    first.release("request", "wrong-token")
    assert first.find("request").status == PROCESSING
    first.release("request", token)
    assert second.find("request").status == PENDING
    assert second.mark("request", REFUSED)
    assert first.claim("request") is None


def test_expired_requests_cannot_be_claimed_or_refused(tmp_path):
    store = _store(tmp_path / "runtime.db")
    row = _request(store, now=time.time() - 1000)
    assert row.expires_at < time.time()
    assert store.claim(row.request_id) is None
    assert not store.mark(row.request_id, REFUSED)
    assert store.open_from("asker") is None
    assert not store.open_for("target")


def test_abandoned_claim_can_be_recovered_without_releasing_new_executor(tmp_path):
    store = _store(tmp_path / "runtime.db")
    _request(store)
    now = time.time()
    first = store.claim("request", now=now)
    assert first
    assert not store.open_for("target", now=now + 1)
    assert store.latest_open_for("target", now=now + 31).request_id == "request"
    second = store.claim("request", now=now + 31)
    assert second and second != first
    store.release("request", first)
    assert store.owns_claim("request", second)
    store.finish("request", "900001")
    store.release("request", second)
    assert store.find("request").status == DONE
    assert store.find("request").result_code == "900001"


def test_request_schema_adds_execution_columns_without_losing_requests(tmp_path):
    path = tmp_path / "runtime.db"
    store = _store(path)
    _request(store)
    with sqlite3.connect(path) as connection:
        connection.execute("ALTER TABLE log_birth_requests DROP COLUMN claim_token")
        connection.execute("ALTER TABLE log_birth_requests DROP COLUMN claim_until")
    rebuilt = _store(path)
    assert rebuilt.find("request").status == PENDING
    assert rebuilt.claim("request") is not None

from dataclasses import replace
from datetime import datetime, timezone
import uuid
from game.core.character.contracts import CharacterCreateCommand
from game.core.asset import InventoryAdjustment
from game.core.database import StateMutation, StateAddress, LocationMutation, TransactionCommand
from game.core.companion.service import _instance_value
from game.features.hunpei import HunpeiError
from game.core.bloodline import dna_matches_gender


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


@pytest.mark.parametrize("gender", ("男", "女"))
def test_birth_orders_actual_parents_and_uses_maternal_race(services, monkeypatch, gender):
    async def run():
        core = services.core
        game_user_id = await _person(services, gender)
        mate = await _mate(services, game_user_id, gender)
        breed = core.bloodline.breed
        observed = []
        def check(father, mother, sex, randomizer):
            observed.append((father, mother))
            assert dna_matches_gender(father, "男") and dna_matches_gender(mother, "女")
            return breed(father, mother, sex, randomizer)
        monkeypatch.setattr(core.bloodline, "breed", check)
        result = await services.features.hunpei.birth(game_user_id, "birth")
        assert len(observed) == 1
        snapshot = await core.bloodline.genealogy_snapshot(game_user_id)
        row = snapshot.value["族谱"][0]
        assert snapshot.value["胎次"] == 1
        assert row["父编号"] == (game_user_id if gender == "男" else mate.companion_id)
        assert row["母编号"] == (mate.companion_id if gender == "男" else game_user_id)
        assert result.newborn.race == (mate.race if gender == "男" else "人族")
        assert dna_matches_gender(row["DNA"], row["性别"])
        assert sum(stack.quantity for stack in await core.asset.inventory_stacks(game_user_id, "160001")) == 2
        assert not result.replayed
    asyncio.run(run())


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


def test_birth_replay_precedes_current_location_companion_and_inventory_checks(services):
    async def run():
        core = services.core
        game_user_id = await _person(services)
        await _mate(services, game_user_id, "男")
        first = await services.features.hunpei.birth(game_user_id, "birth")
        active = await core.companion.active(game_user_id)
        current = await core.location.current(game_user_id)
        inventory = await core.asset.plan_inventory_changes(game_user_id, (InventoryAdjustment("160001", "", -2),))
        await core.database.commit(TransactionCommand(game_user_id, "changed", "判据准备", (
            StateMutation(game_user_id, "companion_active", "main", None, active.version),
            LocationMutation(game_user_id, (15, 17), current.version), *inventory.operations), {}))
        before = await _facts(core, game_user_id)
        replay = await services.features.hunpei.birth(game_user_id, "birth")
        assert replay == replace(first, replayed=True)
        assert await _facts(core, game_user_id) == before
    asyncio.run(run())


@pytest.mark.parametrize("race", ("genealogy", "location", "hosting", "companion"))
def test_birth_refuses_changed_snapshot_without_partial_results(services, monkeypatch, race):
    async def run():
        core = services.core
        game_user_id = await _person(services)
        await _mate(services, game_user_id, "男")
        commit = core.database.commit
        intervened = False
        expected = None
        async def interleave(command):
            nonlocal intervened, expected
            if command.business_type == "婚配生育" and not intervened:
                intervened = True
                if race == "genealogy":
                    await services.features.hunpei.birth(game_user_id, "other-birth")
                elif race == "location":
                    current = await core.location.current(game_user_id)
                    await commit(TransactionCommand(game_user_id, "move", "判据准备", (LocationMutation(game_user_id, (15, 17), current.version),), {}))
                elif race == "hosting":
                    await core.hosting.start(game_user_id, "host", ("闭关",), now=datetime.now(timezone.utc))
                else:
                    active = await core.companion.active(game_user_id)
                    await commit(TransactionCommand(game_user_id, "leave", "判据准备", (StateMutation(game_user_id, "companion_active", "main", None, active.version),), {}))
                expected = await _facts(core, game_user_id)
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(HunpeiError):
            await services.features.hunpei.birth(game_user_id, "birth")
        assert expected is not None and await _facts(core, game_user_id) == expected
        assert await core.database.committed_transaction(game_user_id, "birth") is None
    asyncio.run(run())


def test_simultaneous_birth_same_request_consumes_one_dose_and_one_birth(services):
    async def run():
        core = services.core
        game_user_id = await _person(services)
        await _mate(services, game_user_id, "男")
        results = await asyncio.gather(*(services.features.hunpei.birth(game_user_id, "birth") for _ in range(2)), return_exceptions=True)
        assert any(not isinstance(result, Exception) for result in results)
        assert all(not isinstance(result, Exception) or isinstance(result, HunpeiError) for result in results)
        assert (await core.bloodline.genealogy_snapshot(game_user_id)).value["胎次"] == 1
        assert sum(stack.quantity for stack in await core.asset.inventory_stacks(game_user_id, "160001")) == 2
        assert (await services.features.hunpei.birth(game_user_id, "birth")).replayed
    asyncio.run(run())


@pytest.mark.parametrize("gender", ("男", "女"))
def test_request_acceptance_records_only_asker_and_correct_parents(services, gender):
    async def run():
        core = services.core; feature = services.features.hunpei
        asker = await _person(services, gender)
        target = await _person(services, "女" if gender == "男" else "男")
        asked = await feature.ask(asker, target, "ask-" + asker)
        assert (await feature.ask(asker, target, "ask-" + asker)) == asked
        target_before = await core.bloodline.genealogy_snapshot(target)
        result = await feature.respond(target, asked.request_id, True)
        snapshot, value = await core.bloodline.genealogy_state(asker)
        child = value["族谱"][0]
        assert child["父编号"] == (asker if gender == "男" else target)
        assert child["母编号"] == (target if gender == "男" else asker)
        assert value["胎次"] == 1 and result.result.newborn.code == child["编号"]
        assert await core.bloodline.genealogy_snapshot(target) == target_before
        assert (await core.asset.inventory_stacks(asker, "160001"))[0].quantity == 2
        assert (await core.asset.inventory_stacks(target, "160001"))[0].quantity == 3
        assert feature._requests.find(asked.request_id).status == DONE
        with pytest.raises(HunpeiError, match="处理过"):
            await feature.respond(target, asked.request_id, True)
    asyncio.run(run())


def test_failed_acceptance_restores_pending_and_can_retry(services, monkeypatch):
    async def run():
        core = services.core; feature = services.features.hunpei
        asker = await _person(services); target = await _person(services, "女")
        asked = await feature.ask(asker, target, "ask-" + asker)
        before = await _facts(core, asker)
        commit = core.database.commit
        async def fail(command):
            if command.business_type == "婚配求子":
                command = replace(command, operations=command.operations + (StateMutation(asker, "last", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(HunpeiError):
            await feature.respond(target, asked.request_id, True)
        assert feature._requests.find(asked.request_id).status == PENDING
        assert await _facts(core, asker) == before
        monkeypatch.setattr(core.database, "commit", commit)
        assert (await feature.respond(target, asked.request_id, True)).agreed
    asyncio.run(run())


def test_request_action_gates_and_refusal_during_hosting(services):
    async def run():
        core = services.core; feature = services.features.hunpei
        asker = await _person(services); target = await _person(services, "女")
        asked = await feature.ask(asker, target, "ask-" + asker)
        await core.hosting.start(target, "host", ("闭关",), now=datetime.now(timezone.utc))
        assert (await feature.pending(target))[0].request_id == asked.request_id
        with pytest.raises(HunpeiError):
            await feature.respond(target, asked.request_id, True)
        assert feature._requests.find(asked.request_id).status == PENDING
        assert not (await feature.respond(target, asked.request_id, False)).agreed
        with pytest.raises(HunpeiError):
            await feature.ask(asker, target, "next-" + asker)
    asyncio.run(run())


def test_concurrent_acceptance_and_refusal_settle_once(services):
    async def run():
        core = services.core; feature = services.features.hunpei
        asker = await _person(services); target = await _person(services, "女")
        asked = await feature.ask(asker, target, "ask-" + asker)
        results = await asyncio.gather(feature.respond(target, asked.request_id, True),
            feature.respond(target, asked.request_id, False), return_exceptions=True)
        assert sum(not isinstance(result, BaseException) for result in results) == 1
        row = feature._requests.find(asked.request_id)
        _, value = await core.bloodline.genealogy_state(asker)
        expected = 1 if row.status == DONE else 0
        assert value["胎次"] == expected
        assert (await core.asset.inventory_stacks(asker, "160001"))[0].quantity == 3 - expected
    asyncio.run(run())


def test_committed_acceptance_repairs_missing_log_completion(services, monkeypatch):
    async def run():
        core = services.core; feature = services.features.hunpei
        asker = await _person(services); target = await _person(services, "女")
        asked = await feature.ask(asker, target, "ask-" + asker)
        finish = feature._requests.finish
        monkeypatch.setattr(feature._requests, "finish", lambda *args: None)
        await feature.respond(target, asked.request_id, True)
        before = await _facts(core, asker)
        monkeypatch.setattr(feature._requests, "finish", finish)
        with pytest.raises(HunpeiError, match="处理过"):
            await feature.respond(target, asked.request_id, False)
        assert feature._requests.find(asked.request_id).status == DONE
        assert await _facts(core, asker) == before
    asyncio.run(run())


def test_succession_keeps_birth_generation_and_all_other_assets(services):
    async def run():
        core = services.core; feature = services.features.xuemai
        person = await _person(services); await _mate(services, person, "男")
        born = await services.features.hunpei.birth(person, "birth")
        old = await core.database.get(StateAddress(person, "character", "main"))
        # 模拟上一次活跃在过去的真实存档；绕过通用日戳，只写隔离测试库。
        prior = dict(old.value)
        prior["最近修行日"] = "2000-01-01"
        prior["修行日数"] = 10
        core.database._store.commit(TransactionCommand(person, "past-day", "判据准备", (
            StateMutation(person, "character", "main", prior, old.version),), {}))
        old = await core.database.get(StateAddress(person, "character", "main"))
        before = {row.address: row.value for row in await core.database.list_for_user(person)
                  if row.address.state_type not in ("character", "bloodline_dna", "xuemai_genealogy", "player_state")}
        first = await feature.succession(person, born.newborn.code, "succession")
        snapshot, value = await core.bloodline.genealogy_state(person)
        child = next(row for row in value["族谱"] if row["编号"] == born.newborn.code)
        assert child["代次"] == born.newborn.generation == 0
        assert value["代次"] == 1 and value["胎次"] == 0
        assert first.retired_code == person
        retired = next(row for row in value["族谱"] if row["编号"] == person)
        assert retired["已传位"] and retired["DNA"]
        current = await core.database.get(StateAddress(person, "character", "main"))
        for key in old.value:
            if key not in ("性别", "种族", "诞生", "修行日数", "最近修行日"):
                assert current.value[key] == old.value[key], key
        assert current.value["修行日数"] == 0
        assert current.value["最近修行日"] == datetime.now().date().isoformat()
        after = {row.address: row.value for row in await core.database.list_for_user(person) if row.address in before}
        assert after == before
        assert (await feature.succession(person, born.newborn.code, "succession")) == first
        with pytest.raises(Exception, match="新生儿"):
            await feature.succession(person, born.newborn.code, "new-succession")
        with pytest.raises(Exception, match="其他操作"):
            await feature.succession(person, person, "succession")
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


def test_special_medicines_have_no_grade_and_keep_gift_category_boundary(services):
    async def run():
        core = services.core; person = await _person(services); target = await _person(services, "女")
        from game.core.asset import AssetStateError
        from game.core.gift import GiftSendCommand, GiftError
        for item in ("160001", "160002", "160003", "160004", "160005", "160006"):
            with pytest.raises(AssetStateError, match="无品级"):
                await core.asset.plan_inventory_changes(person, (InventoryAdjustment(item, "01", 1),))
            plan = await core.asset.plan_inventory_changes(person, (InventoryAdjustment(item, "", 1),))
            assert plan.operations[0].state_key == item
            assert set(plan.operations[0].value) == {"编号", "数量"}
            await core.database.commit(TransactionCommand(person, "grant-" + item, "判据准备", plan.operations, {}))
        command = GiftSendCommand(person, target, "gift", item_id="160001", quantity=1)
        with pytest.raises(GiftError):
            await core.gift.send(command)
        snapshot = await core.database.get(StateAddress(target, "inventory", "160001"))
        assert snapshot.value == {"编号": "160001", "数量": 3}
        entry = next(entry for entry in (await core.asset.snapshot(person)).entries if entry.content_id == "160001")
        assert entry.grade_id == entry.grade_name == ""
        inspection = await services.features.chakan_wupin.inspect("160001", person)
        assert inspection.held_grades[0].grade_id == ""
        assert inspection.grade_previews[0].grade_id == ""
        with pytest.raises(AssetStateError):
            await services.features.chakan_wupin.inspect("黄品生育丹", person)
        await services.features.duihuan.redeem(person, "redeem", "VIP888")
        for item in ("160004", "160005"):
            stack = await core.database.get(StateAddress(person, "inventory", item))
            assert set(stack.value) == {"编号", "数量"} and stack.value["数量"] == 2
    asyncio.run(run())


@pytest.mark.parametrize("race", ("location", "hosting"))
def test_acceptance_rechecks_both_participant_versions(services, monkeypatch, race):
    async def run():
        core = services.core; feature = services.features.hunpei
        asker = await _person(services); target = await _person(services, "女")
        asked = await feature.ask(asker, target, "ask-" + asker)
        commit = core.database.commit; intervened = False
        async def interleave(command):
            nonlocal intervened
            if command.business_type == "婚配求子" and not intervened:
                intervened = True
                if race == "location":
                    current = await core.location.current(target)
                    await commit(TransactionCommand(target, "move", "判据准备", (LocationMutation(target, (15, 17), current.version),), {}))
                else:
                    await core.hosting.start(target, "host", ("闭关",), now=datetime.now(timezone.utc))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(HunpeiError):
            await feature.respond(target, asked.request_id, True)
        assert feature._requests.find(asked.request_id).status == PENDING
        assert (await core.bloodline.genealogy_state(asker))[1]["胎次"] == 0
        assert (await core.asset.inventory_stacks(asker, "160001"))[0].quantity == 3
    asyncio.run(run())


def test_birth_winning_succession_race_preserves_all_children(services, monkeypatch):
    async def run():
        core = services.core; person = await _person(services)
        await _mate(services, person, "男")
        born = await services.features.hunpei.birth(person, "birth")
        commit = core.database.commit; intervened = False
        async def interleave(command):
            nonlocal intervened
            if command.business_type == "血脉传位" and not intervened:
                intervened = True
                await services.features.hunpei.birth(person, "second-birth")
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", interleave)
        from game.features.xuemai import XuemaiError
        with pytest.raises(XuemaiError):
            await services.features.xuemai.succession(person, born.newborn.code, "succession")
        _, value = await core.bloodline.genealogy_state(person)
        assert value["代次"] == 0 and value["胎次"] == 2 and len(value["族谱"]) == 2
        assert value["当前壳"] == person
        result = await services.features.xuemai.succession(person, born.newborn.code, "succession")
        _, value = await core.bloodline.genealogy_state(person)
        assert result.generation == 1 and len(value["族谱"]) == 3
        assert all(row["代次"] == 0 for row in value["族谱"])
    asyncio.run(run())



def test_receipt_lookup_waits_for_inflight_asset_commit(services, monkeypatch):
    """同一服务读回执不得在资产已落地、日志尚未提交的间隙返回不存在。"""
    async def run():
        import threading
        from game.core.database import storage
        core = services.core; person = await _person(services)
        entered = threading.Event(); release = threading.Event()
        write = storage._write_log_receipt_on
        def delayed(*args, **kwargs):
            entered.set()
            if not release.wait(5):
                raise AssertionError("receipt barrier timed out")
            return write(*args, **kwargs)
        monkeypatch.setattr(storage, "_write_log_receipt_on", delayed)
        writing = asyncio.create_task(core.database.commit(TransactionCommand(person, "receipt-window", "判据准备", (
            StateMutation(person, "receipt_probe", "main", {"完成": True}, 0),), {"完成": True})))
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            reading = asyncio.create_task(core.database.committed_transaction(person, "receipt-window"))
            await asyncio.sleep(0.03)
            assert not reading.done()
        finally:
            release.set()
        await writing
        result = await reading
        assert result.payload["完成"] is True
    asyncio.run(run())
