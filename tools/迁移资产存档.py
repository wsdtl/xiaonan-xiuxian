"""校验玩家资产行迁移。默认只在一致性副本试迁，--apply 才迁移指定原库。"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from hashlib import sha256
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from plugins.xiuxian.game.core.database.asset_rows import ASSET_TYPES, _weapon_rows, migrate_asset_rows


def _readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def _check(connection: sqlite3.Connection) -> None:
    if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("SQLite 完整性检查失败")


def _table_exists(connection: sqlite3.Connection, table: str) -> bool:
    return bool(connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,)
    ).fetchone())


def _asset_digest(rows):
    digest = sha256()
    counts = Counter()
    for owner, kind, key, value, version, updated in rows:
        _hash_row(digest, (owner, kind, key, value, version, updated))
        counts[kind] += 1
    return tuple(sorted(counts.items())), digest.digest()


def _hash_row(digest, row):
    digest.update(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    digest.update(b"\n")


def _facts(connection: sqlite3.Connection, *, allow_legacy: bool):
    players = sha256()
    count = 0
    has_assets = _table_exists(connection, "asset_state")
    legacy_assets = False

    def rows():
        nonlocal count, legacy_assets
        stored = iter(connection.execute(
            "SELECT game_user_id,state_type,state_key,value_json,version,updated_at "
            "FROM asset_state ORDER BY game_user_id,state_type,state_key"
        )) if has_assets else iter(())
        current = next(stored, None)
        for owner, raw, version, updated in connection.execute(
            "SELECT game_user_id,state_json,version,updated_at FROM player_state ORDER BY game_user_id"
        ):
            count += 1
            states = json.loads(raw)
            assets = []
            if current is not None and current[0] < owner:
                raise ValueError("资产行缺少所属玩家")
            while current is not None and current[0] == owner:
                asset_owner, kind, key, value, asset_version, asset_time = current
                assets.append((asset_owner, kind, key, json.loads(value), asset_version, asset_time))
                current = next(stored, None)
            for logical, entry in tuple(states.items()):
                kind, key = logical.split("/", 1)
                if (kind, key) == ("weapon", "main"):
                    legacy = _weapon_rows(entry["value"])
                elif kind in ASSET_TYPES:
                    legacy = ((kind, key, entry["value"]),)
                else:
                    continue
                if not allow_legacy:
                    raise ValueError("迁移后仍有旧资产正文")
                legacy_assets = True
                assets.extend((owner, kind, key, value, entry["version"], entry["updated_at"])
                              for kind, key, value in legacy)
                del states[logical]
            _hash_row(players, (owner, states, version, updated))
            assets.sort(key=lambda row: row[:3])
            previous = None
            for asset in assets:
                if asset[:3] == previous:
                    raise ValueError("新旧存储同时有同一资产键")
                previous = asset[:3]
                yield asset
        if current is not None:
            raise ValueError("资产行缺少所属玩家")

    assets = _asset_digest(rows())
    tables = {}
    for name, key in (
        ("player_location", "game_user_id"), ("player_space", "game_user_id"),
        ("committed_requests", "game_user_id,request_id"), ("shared_entity", "entity_type,entity_id"),
        ("shared_member", "entity_type,entity_id,game_user_id"),
    ):
        digest = sha256()
        row_count = 0
        if _table_exists(connection, name):
            for row in connection.execute(f"SELECT * FROM {name} ORDER BY {key}"):
                _hash_row(digest, row)
                row_count += 1
        tables[name] = (row_count, digest.digest())
    if has_assets and not legacy_assets:
        invalid = connection.execute("""
            SELECT 1 FROM asset_state AS slot
            WHERE slot.state_type='weapon_slot' AND
            NOT EXISTS (
                SELECT 1 FROM asset_state AS weapon
                WHERE weapon.game_user_id=slot.game_user_id
                  AND weapon.state_type='weapon_instance'
                  AND weapon.state_key=json_extract(slot.value_json, '$.装备')
            ) LIMIT 1
        """).fetchone()
        if invalid:
            raise ValueError("装备未指向本人的武器实例")
    return assets, (count, players.digest()), tables


def _migrate(source: Path, work_dir: Path, *, apply: bool) -> None:
    work_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup = work_dir / f"{source.parent.name}-{source.stem}-{stamp}-迁移前.db"
    draft = work_dir / f"{source.parent.name}-{source.stem}-{stamp}-试迁.db"
    expected = None

    def save_backup() -> None:
        nonlocal expected
        with closing(_readonly(source)) as old, closing(sqlite3.connect(backup)) as saved:
            old.backup(saved)
            _check(saved)
            expected = _facts(saved, allow_legacy=True)
            if _facts(old, allow_legacy=True) != expected:
                raise ValueError("生成备份期间存档发生变化")

    def check_migrated(connection: sqlite3.Connection) -> None:
        _check(connection)
        if _facts(connection, allow_legacy=False) != expected:
            raise ValueError("迁移前后资产、永久状态或请求回执不一致")
        assets, players, tables = expected
        print(f"对账通过：{players[0]} 个玩家，{tables['committed_requests'][0]} 条永久回执，资产 {dict(assets[0])}")

    if apply:
        with closing(sqlite3.connect(source, timeout=2)) as connection:
            migrate_asset_rows(connection, before=save_backup, verify=lambda: check_migrated(connection))
        print(f"已迁移：{source}")
    else:
        save_backup()
        with closing(_readonly(backup)) as saved, closing(sqlite3.connect(draft)) as connection:
            saved.backup(connection)
            migrate_asset_rows(connection, verify=lambda: check_migrated(connection))
            migrate_asset_rows(connection, verify=lambda: check_migrated(connection))
        print(f"试迁副本：{draft}")
    print(f"迁移前备份：{backup}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    arguments = parser.parse_args()
    source = arguments.database.resolve(strict=True)
    if not source.is_file():
        parser.error("必须指定现有 SQLite 文件")
    _migrate(source, arguments.out.resolve(), apply=arguments.apply)


if __name__ == "__main__":
    main()
