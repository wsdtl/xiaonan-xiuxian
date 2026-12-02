"""SQLite 独立资产行及旧存档转换。"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator

from .contracts import DatabaseError

ASSET_TYPES = frozenset({
    "inventory", "cultivation_library", "law_reserve", "formation_reserve",
    "weapon_slot", "weapon_instance",
})
MIGRATION = "asset_rows_v1"

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS asset_state (
        game_user_id TEXT NOT NULL,
        state_type TEXT NOT NULL,
        state_key TEXT NOT NULL,
        value_json TEXT NOT NULL CHECK (json_valid(value_json)),
        version INTEGER NOT NULL CHECK (version > 0),
        updated_at TEXT NOT NULL,
        PRIMARY KEY (game_user_id, state_type, state_key)
    ) WITHOUT ROWID""",
    """CREATE INDEX IF NOT EXISTS ix_asset_state_type
        ON asset_state(state_type, state_key, game_user_id)""",
    """CREATE UNIQUE INDEX IF NOT EXISTS ix_weapon_instance_uid
        ON asset_state(state_key) WHERE state_type = 'weapon_instance'""",
    """CREATE INDEX IF NOT EXISTS ix_weapon_instance_content
        ON asset_state(game_user_id, json_extract(value_json, '$.编号'), state_key)
        WHERE state_type = 'weapon_instance'""",
    """CREATE INDEX IF NOT EXISTS ix_weapon_instance_content_desc
        ON asset_state(game_user_id, json_extract(value_json, '$.编号') DESC, state_key)
        WHERE state_type = 'weapon_instance'""",
    """CREATE TABLE IF NOT EXISTS save_migration (
        migration TEXT PRIMARY KEY
    ) WITHOUT ROWID""",
)


def _encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _weapon_rows(value: object) -> Iterator[tuple[str, str, dict]]:
    if not isinstance(value, dict) or set(value) != {"装备", "实例"}:
        raise DatabaseError("旧存档的武器容器结构无效")
    equipped, instances = value["装备"], value["实例"]
    if not isinstance(instances, dict) or not isinstance(equipped, str) or equipped not in instances:
        raise DatabaseError("旧存档的装备引用无效")
    for uid, instance in instances.items():
        if not uid or not isinstance(instance, dict) or instance.get("唯一编号") != uid:
            raise DatabaseError("旧存档的武器实例编号与键不一致")
        # 旧实例可能记录历史名称。迁移按原样保留，唯一编号由主键承载。
        yield "weapon_instance", uid, {
            field: item for field, item in instance.items() if field != "唯一编号"
        }
    yield "weapon_slot", "main", {"装备": equipped}


def migrate_asset_rows(
    connection: sqlite3.Connection,
    *,
    before: Callable[[], None] | None = None,
    verify: Callable[[], None] | None = None,
) -> None:
    """在单一事务拆出资产，保留原版本、时间与回执。"""

    connection.execute("BEGIN IMMEDIATE")
    try:
        if before is not None:
            before()
        for statement in _SCHEMA:
            connection.execute(statement)
        if connection.execute(
            "SELECT 1 FROM save_migration WHERE migration = ?", (MIGRATION,)
        ).fetchone() is None:
            for owner, raw in connection.execute(
                "SELECT game_user_id, state_json FROM player_state ORDER BY game_user_id"
            ):
                states = json.loads(raw)
                moved = False
                for logical, entry in tuple(states.items()):
                    kind, key = logical.split("/", 1)
                    if kind == "weapon" and key == "main":
                        rows = _weapon_rows(entry["value"])
                    elif kind in ASSET_TYPES:
                        rows = ((kind, key, entry["value"]),)
                    else:
                        continue
                    moved = True
                    for asset_type, asset_key, value in rows:
                        connection.execute(
                            "INSERT INTO asset_state VALUES (?, ?, ?, ?, ?, ?)",
                            (owner, asset_type, asset_key, _encode(value),
                             entry["version"], entry["updated_at"]),
                        )
                    del states[logical]
                if moved:
                    connection.execute(
                        "UPDATE player_state SET state_json = ? WHERE game_user_id = ?",
                        (_encode(states), owner),
                    )
            connection.execute("INSERT INTO save_migration VALUES (?)", (MIGRATION,))
        if verify is not None:
            verify()
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
