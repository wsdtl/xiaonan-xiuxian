"""判据 规范-正式库保护｜测试模式不得指向正式存档，备份能生成并可轮转

域：规范
规则来源：AGENTS.md 红线（database/ 是玩家存档），正式库保护约定
判什么：正式库路径可识别；GAME_TEST_MODE=1 时 ensure_test_database 拒绝正式库、放行临时库；
        backup_database 能生成可打开的副本，并按 keep 清理旧备份。
不判什么：不判服务器是否真的每 6 小时执行一次（那由启动日志证明）。
覆盖：game/config.py、game/core/database/backup.py
"""

from __future__ import annotations

import sqlite3

import pytest

from plugins.xiuxian.game.config import ensure_test_database, is_protected_save, protected_save_paths
from plugins.xiuxian.game.core.database.backup import backup_database
from plugins.xiuxian.game.core.save_integrity import SaveIntegrityService


COVERS = ("plugins/xiuxian/game/config.py", "plugins/xiuxian/game/core/database/backup.py")


def test_protected_paths_are_known() -> None:
    paths = protected_save_paths()
    assert any(path.name == "game.db" for path in paths)
    assert all(is_protected_save(path) for path in paths)
    assert not is_protected_save("晓楠修仙-测试临时/other/game.db")


def test_test_mode_refuses_protected(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("GAME_TEST_MODE", "1")
    with pytest.raises(RuntimeError):
        ensure_test_database(protected_save_paths()[0], label="资产库")
    ensure_test_database(tmp_path / "game.db", label="资产库")


def test_test_mode_off_allows_protected(monkeypatch) -> None:
    monkeypatch.delenv("GAME_TEST_MODE", raising=False)
    ensure_test_database(protected_save_paths()[0], label="资产库")


def test_backup_creates_and_prunes(services) -> None:
    source = services.core.database.path
    backups = source.parent / "backups"
    backups.mkdir()
    for index in range(3):
        (backups / f"game-2026010{index}-000000.db").write_bytes(b"")
    target = backup_database(source, validate=SaveIntegrityService.accept_backup, keep=2)
    assert target is not None and target.is_file()
    remaining = sorted(backups.glob("game-*.db"))
    assert len(remaining) == 2
    assert not SaveIntegrityService.inspect_backup(target).errors


def test_inconsistent_backup_does_not_prune_healthy_archives(services, tmp_path) -> None:
    source = services.core.database.path
    assert source.resolve().is_relative_to(tmp_path.resolve())
    healthy = backup_database(source, validate=SaveIntegrityService.accept_backup, keep=1)
    assert healthy is not None
    with sqlite3.connect(source) as connection:
        connection.execute("INSERT INTO player_space VALUES (?, ?, ?)", ("orphan", "地表", ""))

    target = backup_database(source, validate=SaveIntegrityService.accept_backup, keep=1)

    assert target is not None and target.parent == healthy.parent / "quarantine"
    assert healthy.is_file()
    assert SaveIntegrityService.inspect_backup(target).errors
