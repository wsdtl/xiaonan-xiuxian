"""判据 宗门-108｜宗门炼制事务边界

域：宗门 / 炼制与万珍殿
规则来源：个人材料与灵石扣除、公共成品和个人贡献同事务；自主可行动且位于本宗洞天。
判什么：炼丹器律阵法实际入库、关系位置准入竞争、变参拒绝、并发回放、末条失败回滚。
不判什么：不判美术、个人炼制、宗门资源生产或产量平衡。
覆盖：见 COVERS。
反例：退宗后仍扣料入旧宗；炼丹改品级或圣阵改投入仍回放；末条失败仍扣个人灵石。
"""

import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from game.core.asset import InventoryAdjustment
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import (
    StateAddress,
    StateMutation,
    LocationMutation,
    TransactionCommand,
)
from game.core.location import SpaceChangeCommand
from game.core.sect_facilities import SectFacilityError

COVERS = (
    "game/core/sect_facilities/",
    "game/core/sect_assets/",
    "game/features/zongmen_sheshi/",
    "game/cmd/宗门/refining_common.py",
    "data/玩法/宗门/百炼堂/",
    "data/玩法/宗门/丹鼎阁/",
    "data/玩法/宗门/演阵台/",
    "data/玩法/宗门/万珍殿/",
)
ALWAYS = False
KINDS = ("炼丹", "炼器", "炼阵")


async def _commit(core, user, request, operations):
    return await core.database.commit(
        TransactionCommand(user, request, "判据准备", tuple(operations), {})
    )


async def _prepare(core, kind, grade="01", treasure=""):
    suffix = uuid.uuid4().hex[:9]
    users = []
    for index in range(2):
        user = f"sect-craft-{suffix}-{index}"
        name = (
            "宗炼"
            + "".join(chr(0x4E00 + int(c, 16)) for c in suffix)
            + chr(0x4E20 + index)
        )
        await core.character.create(
            CharacterCreateCommand(user, "create", name, "男", (60, 30), "")
        )
        users.append(user)
    leader, crafter = users
    sect = await core.sect.create(leader, "sect", "炼宗" + suffix, (60, 30))
    await core.sect.invite(leader, crafter, "invite")
    await core.sect.accept(crafter, "accept")
    await core.location.change_space(
        SpaceChangeCommand(crafter, "enter", (crafter,), "芥子空间", sect.space_id)
    )
    defaults = {"灵植": "200001", "兽宝": "210001", "灵矿": "220032"}
    if kind == "炼阵":
        materials = [
            InventoryAdjustment(item, grade, 100000)
            for item in ("200001", "210001", "220032", "220086")
        ]
    else:
        requirements = (
            core.alchemy.requirements("100001")
            if kind == "炼丹"
            else core.forging.requirements("700001")
        )
        materials = [
            InventoryAdjustment(
                row.item_id or defaults[row.category], grade, row.quantity * 10
            )
            for row in requirements
        ]
    plan = await core.asset.plan_inventory_changes(crafter, tuple(materials))
    money = await core.asset.plan_spirit_stone_change(crafter, 10000000)
    await _commit(core, crafter, "grant", (*plan.operations, *money.operations))
    if treasure:
        for request, method in (
            ("acquire", core.innate_treasure.plan_acquire),
            ("equip", core.innate_treasure.plan_equip),
        ):
            plan = await method(crafter, treasure)
            await _commit(core, crafter, request, (plan.operation,))
    return leader, crafter, sect


async def _craft(core, user, kind, request="craft", grade="黄品", investments=None):
    if kind == "炼丹":
        return await core.sect_facilities.refine(user, request, "100001", grade)
    if kind == "炼器":
        return await core.sect_facilities.forge(user, request, "700001")
    return await core.sect_facilities.form(user, request, "530001", grade, investments)


async def _facts(core, user, sect_id):
    return (
        await core.database.list_for_user(user),
        await core.database.get_shared_entity("宗门万珍殿", sect_id),
        await core.location.current(user),
        await core.sect.membership(user),
    )


@pytest.mark.parametrize("kind", KINDS)
def test_outputs_and_replay_after_departure(services, kind):
    async def run():
        core = services.core
        leader, user, sect = await _prepare(core, kind)
        first = await _craft(core, user, kind)
        vault = await core.sect_assets.wanzhen(user)
        product = next(
            row
            for row in vault.entries
            if row.content_id
            == {"炼丹": "100001", "炼器": "700001", "炼阵": "530001"}[kind]
        )
        assert product.quantity == 1
        assert (
            product.category == {"炼丹": "丹药", "炼器": "器律", "炼阵": "阵法"}[kind]
        )
        assert first.product_id == product.content_id
        await services.features.zongmen.leave(user, "leave")
        saved = await _facts(core, user, sect.sect_id)
        replay = await _craft(core, user, kind)
        assert replay == replace(first, replayed=True)
        assert await _facts(core, user, sect.sect_id) == saved

    asyncio.run(run())


@pytest.mark.parametrize("race", ("leave", "kick", "disband", "location", "hosting"))
@pytest.mark.parametrize("kind", KINDS)
def test_commit_rechecks_membership_location_and_state(
    services, monkeypatch, kind, race
):
    async def run():
        core = services.core
        leader, user, sect = await _prepare(core, kind)
        commit = core.database.commit
        expected = None

        async def interleave(command):
            nonlocal expected
            if command.business_type == "宗门" + kind:
                if race == "leave":
                    await core.sect.leave(user, "leave")
                elif race == "kick":
                    await core.sect.kick(leader, user, "kick")
                elif race == "disband":
                    await core.sect.disband(leader, "disband")
                elif race == "location":
                    current = await core.location.current(user)
                    await _commit(
                        core,
                        user,
                        "move",
                        (LocationMutation(user, (60, 30), current.version),),
                    )
                else:
                    await core.hosting.start(
                        user, "hosting", ("闭关",), now=datetime.now(timezone.utc)
                    )
                expected = await _facts(core, user, sect.sect_id)
            return await commit(command)

        monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(SectFacilityError):
            await _craft(core, user, kind)
        assert await _facts(core, user, sect.sect_id) == expected
        assert await core.database.committed_transaction(user, "craft") is None

    asyncio.run(run())


def test_alchemy_grade_parameter_conflict(services):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, "炼丹")
        await _craft(core, user, "炼丹")
        saved = await _facts(core, user, sect.sect_id)
        with pytest.raises(SectFacilityError):
            await _craft(core, user, "炼丹", grade="玄品")
        assert await _facts(core, user, sect.sect_id) == saved

    asyncio.run(run())


def test_sacred_formation_preserves_investment_and_rejects_change(services):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, "炼阵", grade="05")
        preview = await core.sect_facilities.preview_formation(user, "530001", "圣品")
        investment = {
            row.category: row.required for row in preview.assessment.requirements
        }
        result = await _craft(core, user, "炼阵", grade="圣品", investments=investment)
        vault = await core.sect_assets.wanzhen(user)
        entry = next(row for row in vault.entries if row.content_id == "530001")
        assert dict(entry.materials) == investment and entry.quantity == 1
        saved = await _facts(core, user, sect.sect_id)
        other = {key: value + 1 for key, value in investment.items()}
        with pytest.raises(SectFacilityError):
            await _craft(core, user, "炼阵", grade="圣品", investments=other)
        assert await _facts(core, user, sect.sect_id) == saved

    asyncio.run(run())


def test_ungraded_special_medicine_can_be_refined(services):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, "炼丹")
        adjustments = [
            InventoryAdjustment(item, "01", count)
            for item, count in (("200008", 20), ("220032", 20), ("210001", 20))
        ]
        plan = await core.asset.plan_inventory_changes(user, tuple(adjustments))
        await _commit(core, user, "special-material", plan.operations)
        balance = await core.asset.spirit_stone_balance(user)
        money = await core.asset.plan_spirit_stone_change(user, -balance)
        await _commit(core, user, "empty-money", money.operations)
        before_money = await core.asset.spirit_stone_balance(user)
        assert before_money == 0
        result = await core.sect_facilities.refine(user, "special", "160001")
        assert result.grade_or_stage == "无品级"
        assert result.spirit_stone_cost == 0
        assert result.spirit_stones_after == before_money
        entry = next(
            row
            for row in (await core.sect_assets.wanzhen(user)).entries
            if row.content_id == "160001"
        )
        assert entry.grade_id == "" and entry.quantity == 1

    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_final_write_failure_rolls_back_then_concurrent_retry_once(
    services, monkeypatch, kind
):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, kind)
        before = await _facts(core, user, sect.sect_id)
        commit = core.database.commit

        async def fail(command):
            if command.business_type == "宗门" + kind:
                command = replace(
                    command,
                    operations=(
                        *command.operations,
                        StateMutation(user, "craft_probe", "missing", {}, 999),
                    ),
                )
            return await commit(command)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", fail)
            with pytest.raises(SectFacilityError):
                await _craft(core, user, kind)
        assert await _facts(core, user, sect.sect_id) == before
        assert await core.database.committed_transaction(user, "craft") is None
        arrivals = 0
        ready = asyncio.Event()

        async def synchronize(command):
            nonlocal arrivals
            if command.business_type == "宗门" + kind:
                arrivals += 1
                if arrivals == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), 10)
            return await commit(command)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", synchronize)
            results = await asyncio.gather(
                _craft(core, user, kind), _craft(core, user, kind)
            )
        assert {r.replayed for r in results} == {False, True}
        assert replace(results[0], replayed=False) == replace(
            results[1], replayed=False
        )
        entries = (await core.sect_assets.wanzhen(user)).entries
        assert len(entries) == 1 and entries[0].quantity == 1
        contribution = (await core.character.profile(user)).sect_contribution
        assert contribution == results[0].contribution
        assert (
            await core.asset.spirit_stone_balance(user)
            == results[0].spirit_stones_after
        )

    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_busy_at_entry_is_rejected_without_writing(services, kind):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, kind)
        await core.hosting.start(
            user, "hosting", ("闭关",), now=datetime.now(timezone.utc)
        )
        before = await _facts(core, user, sect.sect_id)
        with pytest.raises(SectFacilityError):
            await _craft(core, user, kind)
        assert await _facts(core, user, sect.sect_id) == before

    asyncio.run(run())


@pytest.mark.parametrize(
    "race", ("discount", "treasure", "leave-rejoin", "read-location")
)
def test_price_and_contribution_sources_cannot_change_during_planning(
    services, monkeypatch, race
):
    async def run():
        core = services.core
        leader, user, sect = await _prepare(core, "炼丹", treasure="540011")
        if race == "read-location":
            original = core.sect_facilities.preview_alchemy

            async def preview(*args, **kwargs):
                current = await core.location.current(user)
                await _commit(
                    core,
                    user,
                    "move",
                    (LocationMutation(user, (60, 30), current.version),),
                )
                return await original(*args, **kwargs)

            monkeypatch.setattr(core.sect_facilities, "preview_alchemy", preview)
        else:
            commit = core.database.commit

            async def interleave(command):
                if command.business_type == "宗门炼丹":
                    if race == "discount":
                        plan = await core.character.plan_contribution_change(
                            leader, delta=1000
                        )
                        await _commit(
                            core, leader, "new-contribution", (plan.operation,)
                        )
                    elif race == "treasure":
                        for request, method in (
                            ("acquire-other", core.innate_treasure.plan_acquire),
                            ("equip-other", core.innate_treasure.plan_equip),
                        ):
                            plan = await method(user, "540001")
                            await _commit(core, user, request, (plan.operation,))
                    else:
                        await core.sect.leave(user, "leave")
                        await core.sect.invite(leader, user, "reinvite")
                        await core.sect.accept(user, "rejoin")
                        await core.location.change_space(
                            SpaceChangeCommand(
                                user, "reenter", (user,), "芥子空间", sect.space_id
                            )
                        )
                return await commit(command)

            monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(SectFacilityError):
            await _craft(core, user, "炼丹")
        assert await core.database.committed_transaction(user, "craft") is None
        assert await core.database.get_shared_entity("宗门万珍殿", sect.sect_id) is None

    asyncio.run(run())


def test_treasure_replay_preserves_original_fact_and_read_sources(services):
    async def run():
        core = services.core
        leader, user, sect = await _prepare(core, "炼丹", treasure="540011")
        leader_before = await core.database.list_for_user(leader)
        treasure_before = await core.database.get(
            StateAddress(user, "innate_treasure", "main")
        )
        sect_before = await core.database.get_shared_entity("宗门", sect.sect_id)
        first = await services.features.zongmen_sheshi.craft(
            "炼丹", user, "craft", "100001"
        )
        assert first.treasure_activation is not None
        assert await core.database.list_for_user(leader) == leader_before
        assert (
            await core.database.get(StateAddress(user, "innate_treasure", "main"))
            == treasure_before
        )
        assert (
            await core.database.get_shared_entity("宗门", sect.sect_id) == sect_before
        )
        await services.features.zongmen.leave(user, "leave")
        replay = await services.features.zongmen_sheshi.craft(
            "炼丹", user, "craft", "100001"
        )
        assert replay == replace(first, replayed=True)

    asyncio.run(run())


def test_hall_sacred_grade_does_not_change_town_cap(services):
    async def run():
        core = services.core
        _, user, _ = await _prepare(core, "炼丹", grade="05")
        entries = tuple(
            row
            for row in (await core.asset.snapshot(user)).entries
            if row.category == "基础物品"
        )
        assert (
            core.alchemy.assess("100001", entries, "圣品").medicine_grade_name == "天品"
        )
        hall = await core.sect_facilities.preview_alchemy(user, "100001", "圣品")
        assert hall.assessment.medicine_grade_name == "圣品"
        crafted = await core.sect_facilities.refine(user, "sacred", "100001", "圣品")
        assert crafted.grade_or_stage == "圣品"

    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_command_replays_before_preview_after_departure(services, monkeypatch, kind):
    from game.cmd.宗门 import refining_common, refining_reply

    async def run():
        core = services.core
        _, user, sect = await _prepare(core, kind)
        first = await _craft(core, user, kind)
        await services.features.zongmen.leave(user, "leave")
        before = await _facts(core, user, sect.sect_id)
        query = {"炼丹": "黄品100001", "炼器": "700001", "炼阵": "黄品530001"}[kind]
        replies = []

        async def capture(value):
            replies.append(value)

        monkeypatch.setattr(refining_common, "current_game_services", lambda: services)
        monkeypatch.setattr(refining_common, "send_game_reply", capture)
        await refining_common.dispatch(kind, user, query, "craft", None)
        assert len(replies) == 1
        assert replies[0] == refining_reply.completed(
            services.features.zongmen_sheshi.copy(), replace(first, replayed=True)
        )
        assert await _facts(core, user, sect.sect_id) == before

    asyncio.run(run())


def test_sacred_formations_keep_distinct_investments(services):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, "炼阵", grade="05")
        preview = await core.sect_facilities.preview_formation(user, "530001", "圣品")
        actual = {r.category: r.required for r in preview.assessment.requirements}
        await _craft(core, user, "炼阵", grade="圣品", investments=actual)
        other = {k: v + 1 for k, v in actual.items()}
        await _craft(
            core, user, "炼阵", request="other", grade="圣品", investments=other
        )
        entries = (await core.sect_assets.wanzhen(user)).entries
        assert len(entries) == 2 and all(e.quantity == 1 for e in entries)
        assert {tuple(sorted(e.materials)) for e in entries} == {
            tuple(sorted(actual.items())),
            tuple(sorted(other.items())),
        }
        assert len({e.entry_key for e in entries}) == 2

    asyncio.run(run())


@pytest.mark.parametrize("kind", KINDS)
def test_crafted_product_can_be_granted_back_without_losing_identity(services, kind):
    async def run():
        core = services.core
        leader, user, sect = await _prepare(
            core, kind, grade="05" if kind == "炼阵" else "01"
        )
        await _craft(core, user, kind, grade="圣品" if kind == "炼阵" else "黄品")
        entry = (await core.sect_assets.wanzhen(user)).entries[0]
        await core.location.change_space(
            SpaceChangeCommand(leader, "enter-vault", (leader,), "芥子空间", sect.space_id)
        )
        await core.sect_assets.grant_product(
            leader, "grant-product", user, entry.entry_key
        )
        assert not (await core.sect_assets.wanzhen(user)).entries
        if kind == "炼丹":
            assert (
                sum(
                    row.quantity
                    for row in await core.asset.inventory_stacks(user, entry.content_id)
                )
                == 1
            )
        elif kind == "炼器":
            stack = await core.asset.law_reserve_stack(user, entry.content_id)
            assert stack.quantity == 1
        else:
            records = await core.database.list_for_user(
                user, state_type="formation_reserve"
            )
            assert len(records) == 1
            stack = await core.asset.formation_reserve_stack(
                user, records[0].address.state_key
            )
            assert stack.formation_id == entry.content_id and stack.grade_id == "05"
            assert {key: int(value) for key, value in stack.materials} == dict(
                entry.materials
            )

    asyncio.run(run())
