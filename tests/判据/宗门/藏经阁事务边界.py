"""判据 宗门-107｜藏经阁事务边界

域：宗门 / 藏经阁
规则来源：本宗最高品级借阅、使用权不转移、离宗恢复原功法；原请求回放与提交版本守卫。
判什么：借阅重复及变参、末条失败回滚、准入位置与关系竞争、来源变化和常驻参战一致。
不判什么：不判美术、宗门平衡或功法数值设计。
覆盖：见 COVERS。
反例：来源退宗后仍提交借阅；离开洞天后原请求不能回放；重复借阅覆盖原功法。
"""

import asyncio
import uuid
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from game.core.asset import CultivationAcquisition
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import (
    StateAddress,
    StateMutation,
    LocationMutation,
    TransactionCommand,
)
from game.core.location import SpaceChangeCommand
from game.features.zongmen_cangjing import CangjingFeatureError

COVERS = (
    "game/core/sect_library/",
    "game/features/zongmen_cangjing/",
    "game/core/character/",
    "game/core/database/",
    "game/core/sect/",
    "game/features/zongmen/",
    "data/玩法/宗门/藏经阁/",
)
ALWAYS = False
TECHNIQUE = "400101"
ORIGINAL = "400102"


async def _commit(core, user, request, operations):
    return await core.database.commit(
        TransactionCommand(user, request, "判据准备", tuple(operations), {})
    )


async def _prepare(services):
    core = services.core
    users = []
    suffix = uuid.uuid4().hex[:9]
    for index in range(3):
        user = f"library-{suffix}-{index}"
        users.append(user)
        name = (
            "藏经"
            + "".join(chr(0x4E00 + int(c, 16)) for c in suffix)
            + chr(0x4E20 + index)
        )
        await core.character.create(
            CharacterCreateCommand(user, "create", name, "男", (60, 30), "")
        )
    leader, source, reader = users
    sect = await core.sect.create(leader, "sect", "藏经宗" + suffix, (60, 30))
    for index, user in enumerate(users[1:]):
        await core.sect.invite(leader, user, f"invite-{index}")
        await core.sect.accept(user, "accept")
    for user, content, grade in ((source, TECHNIQUE, "03"), (reader, ORIGINAL, "01")):
        plan = await core.asset.plan_cultivation_acquisitions(
            user, (CultivationAcquisition("功法", content, grade),)
        )
        await _commit(core, user, "grant", plan.operations)
    plan = await core.character.plan_equip(
        reader, category="功法", content_id=ORIGINAL, grade_id="01", slot=1
    )
    await _commit(
        core,
        reader,
        "equip",
        (plan.operation,)
        + ((plan.reserve_operation,) if plan.reserve_operation else ()),
    )
    await core.location.change_space(
        SpaceChangeCommand(reader, "enter", (reader,), "芥子空间", sect.space_id)
    )
    return leader, source, reader, sect


async def _facts(core, reader):
    return await core.database.list_for_user(reader)


def test_replay_after_leaving_and_parameter_conflict(services):
    async def run():
        core = services.core
        _, _, reader, _ = await _prepare(services)
        first = await services.features.zongmen_cangjing.borrow(
            reader, "borrow", TECHNIQUE, 1
        )
        current = await core.location.current(reader)
        await _commit(
            core,
            reader,
            "leave-cave",
            (LocationMutation(reader, (60, 30), current.version),),
        )
        saved = await _facts(core, reader)
        replay = await services.features.zongmen_cangjing.borrow(
            reader, "borrow", TECHNIQUE, 1
        )
        assert replay == replace(first, replayed=True)
        with pytest.raises(CangjingFeatureError):
            await services.features.zongmen_cangjing.borrow(
                reader, "borrow", TECHNIQUE, 2
            )
        assert await _facts(core, reader) == saved

    asyncio.run(run())


@pytest.mark.parametrize(
    "race",
    (
        "reader-leave",
        "reader-kick",
        "disband",
        "source-leave",
        "source-grade",
        "location",
        "hosting",
    ),
)
def test_commit_rejects_changed_borrowing_facts(services, monkeypatch, race):
    async def run():
        core = services.core
        leader, source, reader, sect = await _prepare(services)
        commit = core.database.commit
        expected = None

        async def interleave(command):
            nonlocal expected
            if command.business_type == "藏经阁借阅":
                if race == "reader-leave":
                    await core.sect.leave(reader, "leave")
                elif race == "reader-kick":
                    await core.sect.kick(leader, reader, "kick")
                elif race == "disband":
                    await core.sect.disband(leader, "disband")
                elif race == "source-leave":
                    await core.sect.leave(source, "source-leave")
                elif race == "source-grade":
                    plan = await core.asset.plan_cultivation_acquisitions(
                        source, (CultivationAcquisition("功法", TECHNIQUE, "05"),)
                    )
                    await _commit(core, source, "higher", plan.operations)
                elif race == "location":
                    current = await core.location.current(reader)
                    await _commit(
                        core,
                        reader,
                        "move",
                        (LocationMutation(reader, (60, 30), current.version),),
                    )
                else:
                    await core.hosting.start(
                        reader, "hosting", ("闭关",), now=datetime.now(timezone.utc)
                    )
                expected = await _facts(core, reader)
            return await commit(command)

        monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(CangjingFeatureError):
            await services.features.zongmen_cangjing.borrow(
                reader, "borrow", TECHNIQUE, 1
            )
        assert await _facts(core, reader) == expected
        assert await core.database.committed_transaction(reader, "borrow") is None

    asyncio.run(run())


def test_existing_loan_when_source_leaves(services):
    async def run():
        core = services.core
        _, source, reader, _ = await _prepare(services)
        await services.features.zongmen_cangjing.borrow(reader, "borrow", TECHNIQUE, 1)
        await core.sect.leave(source, "source-leave")
        view = await core.sect_library.view(reader)
        profile = await core.character.profile(reader)
        equipped = next(
            row
            for row in profile.equipped_content
            if row.category == "功法" and row.slot == 1
        )
        assert TECHNIQUE not in {row.content_id for row in view.techniques}
        assert equipped.content_id == TECHNIQUE and equipped.grade == "03"

    asyncio.run(run())


@pytest.mark.parametrize("race", ("new-owner", "source-delete", "member-join"))
def test_source_set_is_guarded_at_commit(services, monkeypatch, race):
    async def run():
        core = services.core
        leader, source, reader, sect = await _prepare(services)
        commit = core.database.commit

        async def interleave(command):
            if command.business_type == "藏经阁借阅":
                if race == "new-owner":
                    plan = await core.asset.plan_cultivation_acquisitions(
                        leader, (CultivationAcquisition("功法", TECHNIQUE, "05"),)
                    )
                    await _commit(core, leader, "new-owner", plan.operations)
                elif race == "source-delete":
                    snapshot = await core.database.get(
                        StateAddress(source, "cultivation_library", TECHNIQUE)
                    )
                    await _commit(
                        core,
                        source,
                        "delete",
                        (
                            StateMutation(
                                source,
                                "cultivation_library",
                                TECHNIQUE,
                                None,
                                snapshot.version,
                            ),
                        ),
                    )
                else:
                    await core.sect.leave(source, "leave-source")
                    await core.sect.invite(leader, source, "invite-again")
                    await core.sect.accept(source, "accept-again")
            return await commit(command)

        monkeypatch.setattr(core.database, "commit", interleave)
        with pytest.raises(CangjingFeatureError):
            await services.features.zongmen_cangjing.borrow(
                reader, "borrow", TECHNIQUE, 1
            )
        assert await core.database.committed_transaction(reader, "borrow") is None
        profile = await core.character.profile(reader)
        assert (
            next(
                row
                for row in profile.equipped_content
                if row.category == "功法" and row.slot == 1
            ).content_id
            == ORIGINAL
        )

    asyncio.run(run())


def test_snapshot_grade_and_new_borrow_grade(services):
    async def run():
        core = services.core
        leader, source, reader, sect = await _prepare(services)
        sect_before = await core.database.get_shared_entity("宗门", sect.sect_id)
        source_before = await core.database.list_for_user(source)
        members_before = await core.database.list_shared_members("宗门", sect.sect_id)
        first = await services.features.zongmen_cangjing.borrow(
            reader, "borrow", TECHNIQUE, 1
        )
        assert (
            await core.database.get_shared_entity("宗门", sect.sect_id) == sect_before
        )
        assert await core.database.list_for_user(source) == source_before
        assert (
            await core.database.list_shared_members("宗门", sect.sect_id)
            == members_before
        )
        plan = await core.asset.plan_cultivation_acquisitions(
            source, (CultivationAcquisition("功法", TECHNIQUE, "05"),)
        )
        await _commit(core, source, "higher", plan.operations)
        profile = await core.character.profile(reader)
        assert (
            next(
                row
                for row in profile.equipped_content
                if row.category == "功法" and row.slot == 1
            ).grade
            == "03"
        )
        replay = await services.features.zongmen_cangjing.borrow(
            reader, "borrow", TECHNIQUE, 1
        )
        assert replay == replace(first, replayed=True)
        newer = await services.features.zongmen_cangjing.borrow(
            reader, "borrow-higher", TECHNIQUE, 1
        )
        assert newer.technique.grade_id == "05"
        slot = await core.database.get(StateAddress(reader, "cultivation", "main"))
        assert slot.value["功法"][0]["藏经阁借阅"]["原功法"]["编号"] == ORIGINAL
        assert (
            await core.database.get(
                StateAddress(reader, "cultivation_library", TECHNIQUE)
            )
            is None
        )
        profile = await core.character.profile(reader)
        combatant = await core.character.combatant(reader)
        build = next(
            row
            for row in combatant.build
            if row.section == "功法" and row.content_id == TECHNIQUE
        )
        assert build.power_multiplier == core.asset.grade("05").ability_multiplier
        for key in ("力量", "气血上限", "精神上限", "神魂上限", "防御", "速度"):
            assert combatant.attributes[key] == dict(profile.standing_attributes)[key]
        await services.features.zongmen.leave(reader, "leave")
        restored = await core.database.get(StateAddress(reader, "cultivation", "main"))
        assert restored.value["功法"][0]["编号"] == ORIGINAL

    asyncio.run(run())


@pytest.mark.parametrize("slot", (True, 1.0, 0, -1, 99))
def test_invalid_slots_do_not_write(services, slot):
    async def run():
        core = services.core
        _, _, reader, _ = await _prepare(services)
        before = await _facts(core, reader)
        with pytest.raises(CangjingFeatureError):
            await services.features.zongmen_cangjing.borrow(
                reader, "invalid", TECHNIQUE, slot
            )
        assert await _facts(core, reader) == before
        assert await core.database.committed_transaction(reader, "invalid") is None

    asyncio.run(run())


def test_last_guard_failure_rolls_back_and_retry(services, monkeypatch):
    from game.core.database import storage
    from game.core.database import StateConflictError

    async def run():
        core = services.core
        _, _, reader, _ = await _prepare(services)
        before = await _facts(core, reader)
        original = storage._apply_mutation
        failed = False

        def fail(connection, mutation, *args, **kwargs):
            nonlocal failed
            if (
                mutation.check_only
                and mutation.game_user_id == reader
                and mutation.state_type == "cultivation_library"
            ):
                failed = True
                raise StateConflictError("判据末条守卫失败")
            return original(connection, mutation, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(storage, "_apply_mutation", fail)
            with pytest.raises(CangjingFeatureError):
                await services.features.zongmen_cangjing.borrow(
                    reader, "borrow", TECHNIQUE, 1
                )
        assert failed
        assert await _facts(core, reader) == before
        assert await core.database.committed_transaction(reader, "borrow") is None
        results = await asyncio.gather(
            *(
                services.features.zongmen_cangjing.borrow(
                    reader, "borrow", TECHNIQUE, 1
                )
                for _ in range(2)
            )
        )
        assert {row.replayed for row in results} == {False, True}

    asyncio.run(run())


def test_duplicate_content_and_empty_slot_restore(services):
    async def run():
        core = services.core
        _, _, reader, _ = await _prepare(services)
        await services.features.zongmen_cangjing.borrow(reader, "borrow", TECHNIQUE, 2)
        before = await _facts(core, reader)
        with pytest.raises(CangjingFeatureError):
            await services.features.zongmen_cangjing.borrow(
                reader, "duplicate", TECHNIQUE, 1
            )
        assert await _facts(core, reader) == before
        await services.features.zongmen.leave(reader, "leave")
        restored = await core.database.get(StateAddress(reader, "cultivation", "main"))
        assert restored.value["功法"][0]["编号"] == ORIGINAL
        assert restored.value["功法"][1] is None

    asyncio.run(run())


@pytest.mark.parametrize("operation", ("leave", "kick", "disband"))
def test_departure_failure_does_not_leave_a_live_loan(services, monkeypatch, operation):
    from game.core.database import storage, StateConflictError
    from game.features.zongmen import SectFeatureError

    async def run():
        core = services.core
        leader, _, reader, _ = await _prepare(services)
        await services.features.zongmen_cangjing.borrow(reader, "borrow", TECHNIQUE, 1)
        original = storage._apply_mutation

        def fail(connection, mutation, *args, **kwargs):
            if mutation.game_user_id == reader and mutation.state_type == "cultivation":
                raise StateConflictError("判据还原失败")
            return original(connection, mutation, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(storage, "_apply_mutation", fail)
            with pytest.raises(SectFeatureError):
                if operation == "leave":
                    await services.features.zongmen.leave(reader, "leave")
                elif operation == "kick":
                    profile = await core.character.profile(reader)
                    await services.features.zongmen.kick(leader, profile.name, "kick")
                else:
                    await services.features.zongmen.disband(leader, "disband")
        assert await core.sect.membership(reader) is not None

    asyncio.run(run())


@pytest.mark.parametrize("kind", ("state", "entity"))
def test_read_guards_compare_facts_and_do_not_write(services, kind):
    from game.core.database import SharedEntityMutation, StateConflictError

    async def run():
        core = services.core
        _, _, reader, sect = await _prepare(services)
        if kind == "state":
            snapshot = await core.database.get(
                StateAddress(reader, "character", "main")
            )
            guard = StateMutation(
                reader,
                "character",
                "main",
                snapshot.value,
                snapshot.version,
                check_only=True,
            )
        else:
            snapshot = await core.database.get_shared_entity("宗门", sect.sect_id)
            guard = SharedEntityMutation(
                "宗门", sect.sect_id, snapshot.value, snapshot.version, check_only=True
            )
        before = await _facts(core, reader)
        await _commit(core, reader, "read-guard", (guard,))
        assert await _facts(core, reader) == before
        if kind == "entity":
            assert (
                await core.database.get_shared_entity("宗门", sect.sect_id) == snapshot
            )
        bad = replace(guard, value={**dict(snapshot.value), "判据额外事实": True})
        with pytest.raises(StateConflictError):
            await _commit(core, reader, "bad-guard", (bad,))
        assert await core.database.committed_transaction(reader, "bad-guard") is None
        assert await _facts(core, reader) == before

    asyncio.run(run())


@pytest.mark.parametrize("race", ("new-loan", "members-change"))
def test_departure_plans_guard_the_read_interval(services, monkeypatch, race):
    from game.features.zongmen import SectFeatureError

    async def run():
        core = services.core
        leader, source, reader, sect = await _prepare(services)
        if race == "new-loan":
            original = core.sect.leave

            async def interleave(*args, **kwargs):
                await services.features.zongmen_cangjing.borrow(
                    reader, "borrow", TECHNIQUE, 1
                )
                return await original(*args, **kwargs)

            monkeypatch.setattr(core.sect, "leave", interleave)
            with pytest.raises(SectFeatureError):
                await services.features.zongmen.leave(reader, "leave")
        else:
            original = core.sect.disband

            async def interleave(*args, **kwargs):
                await core.sect.leave(source, "source-leave")
                await core.sect.invite(leader, source, "invite-again")
                await core.sect.accept(source, "accept-again")
                return await original(*args, **kwargs)

            monkeypatch.setattr(core.sect, "disband", interleave)
            with pytest.raises(SectFeatureError):
                await services.features.zongmen.disband(leader, "disband")
        assert await core.sect.membership(reader) is not None
        assert await core.sect.sect(sect.sect_id) is not None

    asyncio.run(run())
