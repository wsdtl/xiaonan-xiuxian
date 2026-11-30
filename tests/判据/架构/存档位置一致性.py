"""判据｜存档位置一致性

验证一致性检查从存档快照读取角色与位置事实，以及空间事务拒绝异常时保持原子性。
"""

import asyncio
import sqlite3
from contextlib import closing

import pytest
from launch.adapter.command_guard import registered_command_guards

from plugins.xiuxian.game import app
from plugins.xiuxian.game.core.character import CharacterCreateCommand
from plugins.xiuxian.game.core.database import LocationMutation, StateAddress, StateMutation, TransactionCommand
from plugins.xiuxian.game.core.database.backup import backup_database
from plugins.xiuxian.game.core.save_integrity import SaveIntegrityError


COVERS = (
    "plugins/xiuxian/game/core/save_integrity/",
    "plugins/xiuxian/game/core/database/__init__.py",
    "plugins/xiuxian/game/core/database/contracts.py",
    "plugins/xiuxian/game/core/database/service.py",
    "plugins/xiuxian/game/core/database/storage.py",
)


async def _create(core, user, name):
    await core.character.create(CharacterCreateCommand(user, "create", name, "男", (15, 17), ""))


def _codes(issues):
    return {(issue.game_user_id, issue.code) for issue in issues}


def test_inspection_reads_character_identity_and_legacy_space_fallback(services):
    async def run():
        core = services.core
        await _create(core, "missing", "缺位修士")
        await _create(core, "legacy", "旧档修士")
        await _create(core, "valid", "常驻修士")
        await _create(core, "bad-surface", "地表异常")
        await _create(core, "bad-space", "空间异常")
        with closing(sqlite3.connect(core.database.path)) as connection, connection:
            connection.execute("DELETE FROM player_location WHERE game_user_id = 'missing'")
            connection.execute("DELETE FROM player_space WHERE game_user_id = 'legacy'")
            connection.execute("UPDATE player_space SET space_type = '地表', space_id = 'unexpected' WHERE game_user_id = 'bad-surface'")
            connection.execute("UPDATE player_space SET space_type = '芥子空间', space_id = '' WHERE game_user_id = 'bad-space'")
            connection.execute(
                "INSERT INTO player_location SELECT 'orphan', x, y, version, updated_at "
                "FROM player_location WHERE game_user_id = 'valid'"
            )
        report = core.save_integrity.inspect_backup(core.database.path)
        assert _codes(report.errors) == {
            ("missing", "character_without_location"),
            ("missing", "space_without_location"),
            ("orphan", "location_without_character"),
            ("bad-surface", "invalid_space"),
            ("bad-space", "invalid_space"),
        }
        assert _codes(report.warnings) == {
            ("legacy", "location_without_space"),
            ("orphan", "location_without_space"),
        }
        legacy = await core.location.current("legacy")
        assert legacy.space_type == "地表"
        await core.database.commit(TransactionCommand(
            "legacy", "check", "位置事实校验",
            (LocationMutation("legacy", legacy.xy, legacy.version, check_only=True),), {},
        ))
        assert await core.database.get_location("missing") is None
        assert not core.save_integrity.accept_backup(core.database.path)
        for user in ("bad-surface", "bad-space"):
            location = await core.location.current(user)
            with pytest.raises(SaveIntegrityError) as denial:
                await core.database.commit(TransactionCommand(
                    user, "check", "位置事实校验",
                    (LocationMutation(user, location.xy, location.version, check_only=True),), {},
                ))
            assert _codes(denial.value.report.errors) == {(user, "invalid_space")}
            assert await core.database.committed_transaction(user, "check") is None
            assert await core.location.current(user) == location

    asyncio.run(run())


def test_dedicated_log_captures_integrity_checks_across_lifecycle(services):
    from plugins.xiuxian.game.cmd.access_guard import GAME_GUARD_NAME, SPACE_GUARD_NAME

    guard_names = {GAME_GUARD_NAME, SPACE_GUARD_NAME}
    assert guard_names.isdisjoint(entry.name for entry in registered_command_guards())
    database_path = services.core.database.path
    asyncio.run(_create(services.core, "log-probe", "告警修士"))
    asyncio.run(_create(services.core, "broken-state", "损档修士"))
    asyncio.run(_create(services.core, "healthy", "正常修士"))
    with closing(sqlite3.connect(database_path)) as connection, connection:
        connection.execute("DELETE FROM player_location WHERE game_user_id = 'log-probe'")
        connection.execute("UPDATE player_state SET state_json = '{' WHERE game_user_id = 'broken-state'")

    app.initialize_game_services()
    try:
        assert [entry.name for entry in registered_command_guards() if entry.name in guard_names] == [
            GAME_GUARD_NAME, SPACE_GUARD_NAME,
        ]
        core = app.current_game_services().core
        assert core.database.path == database_path
        backup = backup_database(database_path, validate=core.save_integrity.accept_backup)
        assert backup.parent.name == "quarantine"
        with pytest.raises(SaveIntegrityError):
            asyncio.run(core.database.commit(TransactionCommand(
                "log-probe", "log-request", "位置事实校验",
                (LocationMutation("log-probe", None, 0, check_only=True),), {},
            )))
        damaged = asyncio.run(core.location.current("broken-state"))
        with pytest.raises(SaveIntegrityError) as denial:
            asyncio.run(core.database.commit(TransactionCommand(
                "broken-state", "broken-check", "位置事实校验",
                (LocationMutation("broken-state", damaged.xy, damaged.version, check_only=True),), {},
            )))
        assert _codes(denial.value.report.errors) == {("broken-state", "invalid_persistent_state")}
        healthy = asyncio.run(core.location.current("healthy"))
        asyncio.run(core.database.commit(TransactionCommand(
            "healthy", "healthy-check", "位置事实校验",
            (LocationMutation("healthy", healthy.xy, healthy.version, check_only=True),), {},
        )))
    finally:
        app.shutdown_game_services()
    assert guard_names.isdisjoint(entry.name for entry in registered_command_guards())

    log_path = database_path.with_name("save-integrity.log")
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines and all("存档一致性 |" in line for line in lines)
    for phase in ("启动检查", "备份检查", "事务写入前"):
        assert any(phase in line and "log-probe" in line and "character_without_location" in line for line in lines)
        assert any(phase in line and "broken-state" in line and "invalid_persistent_state" in line for line in lines)
    assert any("事务写入前" in line and "log-request" in line for line in lines)
    core.save_integrity.inspect_backup(database_path)
    assert log_path.read_text(encoding="utf-8").splitlines() == lines


def test_spatial_guard_preserves_replay_and_rolls_back_new_inconsistency(services):
    async def run():
        core = services.core
        database = core.database
        await _create(core, "present", "在位修士")
        await _create(core, "missing", "失位修士")
        present = await core.location.current("present")
        missing = await core.location.current("missing")
        checked = TransactionCommand(
            "missing", "check", "位置事实校验",
            (LocationMutation("missing", missing.xy, missing.version, check_only=True),), {},
        )
        receipt = await database.commit(checked)
        with closing(sqlite3.connect(database.path)) as connection, connection:
            connection.execute("DELETE FROM player_location WHERE game_user_id = 'missing'")
            connection.execute("DELETE FROM player_space WHERE game_user_id = 'missing'")
        assert (await database.commit(checked)).transaction_id == receipt.transaction_id
        with pytest.raises(SaveIntegrityError) as denial:
            await database.commit(TransactionCommand(
                "missing", "new-check", "位置事实校验",
                (LocationMutation("missing", None, 0, check_only=True),), {},
            ))
        assert _codes(denial.value.report.errors) == {("missing", "character_without_location")}
        assert await database.committed_transaction("missing", "new-check") is None
        unrelated = StateMutation("missing", "audit", "main", {"count": 1}, 0)
        await database.commit(TransactionCommand("missing", "audit", "审计探针", (unrelated,), {}))

        audit = StateMutation("present", "audit", "main", {"count": 1}, 0)
        attempts = (
            (LocationMutation("present", None, present.version), "present", "character_without_location"),
            (LocationMutation("orphan", (15, 17), 0), "orphan", "location_without_character"),
            (StateMutation("new", "character", "main", {}, 0), "new", "character_without_location"),
        )
        for index, (operation, user, code) in enumerate(attempts):
            request = f"invalid-{index}"
            with pytest.raises(SaveIntegrityError) as denial:
                await database.commit(TransactionCommand("present", request, "事务探针", (audit, operation), {}))
            assert _codes(denial.value.report.errors) == {(user, code)}
            assert await database.committed_transaction("present", request) is None
            assert await database.get(StateAddress("present", "audit", "main")) is None
        assert await core.location.current("present") == present
        assert await database.get_location("orphan") is None
        assert await database.get(StateAddress("new", "character", "main")) is None

    asyncio.run(run())
