"""核心数据库的 SQLite 内部实现；不属于跨服务公共接口。"""

from __future__ import annotations

import base64
import hashlib
from heapq import merge
from itertools import groupby, islice
import json
import zlib
import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager, suppress
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock
from time import perf_counter_ns
from uuid import uuid4

from plugins.xiuxian.game.core.data import freeze_json

from .asset_rows import ASSET_TYPES, migrate_asset_rows
from .contracts import (
    StorageCounts,
    TransactionLogWriter,
    CommittedTransaction,
    DatabaseError,
    IdempotencyConflictError,
    LocationMutation,
    LocationRecord,
    MutationChange,
    NearbyLocationRecord,
    SharedConstraintError,
    SharedEntityMutation,
    SharedEntityRecord,
    SharedMemberMutation,
    SharedMemberRecord,
    StateAddress,
    StateConflictError,
    StateMutation,
    StateSnapshot,
    StoredSpatialFacts,
    TransactionCommand,
    TransactionReceipt,
    TransactionValidator,
)

_SHARED_ENTITY_ID_FIELDS = {
    "宗门": "编号",
    "宗门同行": "宗门编号",
    "宗门万珍殿": "宗门编号",
    "宗门灵脉": "宗门编号",
    "宗门灵田": "宗门编号",
    "托管计划": "托管编号",
    "宗门战": "宗门战编号",
}

#: 一次请求（一条命令）范围内的只读连接缓存。请求之外恒为 None —— 句柄不跨请求存活。
_REQUEST_CONNECTIONS: ContextVar["_RequestConnections | None"] = ContextVar(
    "core_database_request_connections", default=None
)


class _ReusableConnection:
    """请求范围内复用的一条连接。

    它只由**创建它的那个线程**取用（缓存键里带线程身份），所以不会有两条线程同时
    用它；而收尾常常发生在另一条线程上（命令跑完的那条），因此以
    `check_same_thread=False` 建，并用一把小锁保证「关闭」不与「使用」交叉：正在被
    使用时先记作待退休，由释放它的那条线程顺手关闭。
    """

    __slots__ = ("_connection", "_lock", "_using", "_retire", "_closed")

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._lock = RLock()
        self._using = 0
        self._retire = False
        self._closed = False

    @contextmanager
    def hold(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._using += 1
        try:
            yield self._connection
        finally:
            with self._lock:
                self._using -= 1
                if self._retire and not self._using:
                    self._close_locked()

    def retire(self) -> None:
        """请求收尾：没人用就立刻关，有人用就等它释放时关。"""

        with self._lock:
            if self._using:
                self._retire = True
            else:
                self._close_locked()

    def _close_locked(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._connection.close()


class _RequestConnections:
    """一次请求内的连接缓存：按「库路径 + 连接参数 + 线程」各留一条。"""

    def __init__(self) -> None:
        self._entries: dict[tuple, _ReusableConnection] = {}
        self._lock = RLock()
        self._closed = False

    def acquire(
        self,
        key: tuple,
        factory: Callable[[], sqlite3.Connection],
    ) -> _ReusableConnection | None:
        """取本线程在这条库路径上的连接；请求已收尾时给 None（退回新建连接）。"""

        with self._lock:
            if self._closed:
                return None
            entry = self._entries.get(key)
            if entry is None:
                entry = _ReusableConnection(factory())
                self._entries[key] = entry
            return entry

    def close_all(self) -> None:
        """收尾：先关掉「还能进缓存」这条路，再逐条退休。"""

        with self._lock:
            self._closed = True
            entries = tuple(self._entries.values())
            self._entries.clear()
        for entry in entries:
            entry.retire()


def open_request_connections() -> Callable[[], None]:
    """开启一次请求范围内的连接复用，返回收尾函数。

    驱动器在一条消息开始时调用；返回的收尾函数在**这条消息处理完**时调用（守卫拦下、
    业务抛错、提前 return 三条路径都会走到）：它先让缓存不再接受新的取用，再关闭其中
    每一条连接。取用一律按**当时的库路径**作键，两次请求之间换库（快照回档、测试换库）
    自然拿到新连接，不会把旧句柄借出去；请求之外没有缓存，读取照旧每次新建连接。
    """

    cache = _RequestConnections()
    token = _REQUEST_CONNECTIONS.set(cache)

    def close() -> None:
        cache.close_all()
        with suppress(ValueError):
            _REQUEST_CONNECTIONS.reset(token)

    return close


_PERMANENT_RECEIPT_LIMIT = 66
_TEMPORARY_RECEIPT_LIMIT = 100

_PERMANENT_RECEIPT_RETENTION = timedelta(hours=24)
"""当前玩家提交新的永久请求时使用的回执清理窗口。"""

_PACK_PREFIX = "gz:"
_PERMANENT_REQUEST_TABLE = "main.committed_requests"
_TEMPORARY_REQUEST_TABLE = "runtime.log_temporary_requests"
_REQUEST_TABLES = (_PERMANENT_REQUEST_TABLE, _TEMPORARY_REQUEST_TABLE)


class _StateConnection(sqlite3.Connection):
    """连接只携带领域在启动期登记的存储归属，不解释玩法。"""

    temporary_state_types: frozenset[str] = frozenset()
    temporary_business_types: frozenset[str] = frozenset()


def _read_request_on(connection, game_user_id: str, request_id: str):
    found = None
    for table in _REQUEST_TABLES:
        row = connection.execute(
            f"SELECT transaction_id, business_type, changes_json, committed_at "
            f"FROM {table} WHERE game_user_id = ? AND request_id = ?",
            (game_user_id, request_id),
        ).fetchone()
        if row is not None:
            if found is not None:
                raise IdempotencyConflictError("请求编号跨存储重复")
            found = row
    return found


def _write_request_on(connection, transaction_id, command, changes_json, committed_at):
    temporary = command.business_type in connection.temporary_business_types
    table = _TEMPORARY_REQUEST_TABLE if temporary else _PERMANENT_REQUEST_TABLE
    limit = _TEMPORARY_RECEIPT_LIMIT if temporary else _PERMANENT_RECEIPT_LIMIT
    connection.execute(
        f"INSERT INTO {table} "
        "(transaction_id, game_user_id, request_id, business_type, changes_json, committed_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (transaction_id, command.game_user_id, command.request_id,
         command.business_type, changes_json, committed_at),
    )
    # 仅访问当前玩家的索引区间，不在提交路径枚举其他玩家。
    connection.execute(
        f"DELETE FROM {table} WHERE game_user_id = ? AND rowid IN "
        f"(SELECT rowid FROM {table} WHERE game_user_id = ? "
        "ORDER BY rowid DESC LIMIT -1 OFFSET ?)",
        (command.game_user_id, command.game_user_id, limit),
    )
    # 保留记录仍用于回放与意图核验。仅在写入新永久请求时清理本玩家旧记录。
    if not temporary:
        cutoff = (
            datetime.fromisoformat(committed_at) - _PERMANENT_RECEIPT_RETENTION
        ).isoformat(timespec="microseconds")
        connection.execute(
            f"DELETE FROM {table} WHERE game_user_id = ? AND committed_at < ?",
            (command.game_user_id, cutoff),
        )


def _pack_json(text: str) -> str:
    """把大载荷压成 gz:base64 存库；读时由 _unpack_json 透明还原。"""
    if not text or text.startswith(_PACK_PREFIX):
        return text
    return _PACK_PREFIX + base64.b64encode(
        zlib.compress(text.encode("utf-8"), 6)
    ).decode("ascii")


def _unpack_json(stored: object) -> str:
    """只读取当前压缩载荷格式。"""
    text = str(stored)
    if not text.startswith(_PACK_PREFIX):
        raise ValueError("存储载荷必须使用当前压缩格式")
    return zlib.decompress(base64.b64decode(text[len(_PACK_PREFIX) :])).decode("utf-8")

    # 玩家存档：每玩家一行，行内为 { 类型/键: {value, version, updated_at} }。


_ENTRY_VALUE = "value"
_ENTRY_VERSION = "version"
_ENTRY_UPDATED = "updated_at"


#: `player_state` 的期望列：建表 DDL 与「补缺列」都从这里出，只此一处。
_PLAYER_STATE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("game_user_id", "TEXT PRIMARY KEY"),
    ("state_json", "TEXT NOT NULL"),
    ("version", "INTEGER NOT NULL CHECK (version > 0)"),
    ("updated_at", "TEXT NOT NULL"),
)


def _rename_legacy_column(connection, table: str, old: str, new: str) -> None:
    """按声明演进列名；来源列存在且目标列缺失时执行改名。"""
    actual = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    if old in actual and new not in actual:
        connection.execute(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}")


def _sync_columns(
    connection, table: str, expected: tuple[tuple[str, str], ...]
) -> None:
    """把表结构对齐到期望列：只补缺列，不删不改（O(表列数)，不碰任何行）。

    `ALTER TABLE ADD COLUMN` 不幂等（重复执行报错），所以先问 `PRAGMA table_info`。
    只比列名集合：类型与默认值不比——SQLite 改类型要重建表，代价远超收益。
    """

    actual = {row[1] for row in connection.execute(f"PRAGMA table_info({table })")}
    for name, ddl in expected:
        if name not in actual:
            connection.execute(f"ALTER TABLE {table } ADD COLUMN {name } {ddl }")


def _logical_key(state_type: str, state_key: str) -> str:
    return f"{state_type }/{state_key }"


def _decode_permanent_state(raw: str) -> dict[str, dict[str, object]]:
    entries = json.loads(raw)
    if not isinstance(entries, dict):
        raise DatabaseError("持久状态正文必须是对象")
    return entries


def _asset_entries(connection, *, owner=None, kind=None, key=None):
    conditions, parameters = [], []
    for column, value in (("game_user_id", owner), ("state_type", kind), ("state_key", key)):
        if value is not None:
            conditions.append(f"{column} = ?")
            parameters.append(value)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    for user, asset_type, asset_key, raw, version, updated_at in connection.execute(
        "SELECT game_user_id, state_type, state_key, value_json, version, updated_at "
        "FROM asset_state" + where, parameters,
    ):
        yield user, _logical_key(asset_type, asset_key), {
            _ENTRY_VALUE: json.loads(raw), _ENTRY_VERSION: version, _ENTRY_UPDATED: updated_at,
        }


def _read_state_entry(connection, address: StateAddress):
    if address.state_type in ASSET_TYPES:
        return next((entry for _, _, entry in _asset_entries(
            connection, owner=address.game_user_id, kind=address.state_type, key=address.state_key,
        )), None)
    return _load_logical_state(connection, address.game_user_id, address.state_type).get(
        _logical_key(address.state_type, address.state_key)
    )


def _load_logical_state(
    connection: _StateConnection, game_user_id: str, state_type: str | None = None,
) -> dict[str, dict[str, object]]:
    """按登记归属读取；临时记录不存在时不回退读取存档中的同名内容。"""
    entries = {}
    if state_type in ASSET_TYPES:
        return {key: entry for _, key, entry in _asset_entries(
            connection, owner=game_user_id, kind=state_type
        )}
    if state_type not in connection.temporary_state_types:
        row = connection.execute(
            "SELECT state_json FROM player_state WHERE game_user_id = ?", (game_user_id,)
        ).fetchone()
        if row is not None:
            entries.update({key: entry for key, entry in _decode_permanent_state(row[0]).items()
                            if key.split("/", 1)[0] not in connection.temporary_state_types})
    if state_type is None or state_type in connection.temporary_state_types:
        query = "SELECT state_type, state_key, value_json, version, updated_at FROM runtime.log_temporary_state WHERE game_user_id = ?"
        parameters = [game_user_id]
        if state_type is not None:
            query += " AND state_type = ?"
            parameters.append(state_type)
        for row in connection.execute(query, parameters):
            if row[0] in connection.temporary_state_types:
                entries[_logical_key(row[0], row[1])] = {
                    _ENTRY_VALUE: json.loads(row[2]), _ENTRY_VERSION: row[3], _ENTRY_UPDATED: row[4],
                }
    if state_type is None:
        entries.update((key, entry) for _, key, entry in _asset_entries(connection, owner=game_user_id))
    return entries


def _selected_state_rows(connection, state_types: frozenset[str]):
    temporary = state_types & connection.temporary_state_types
    assets = state_types & ASSET_TYPES
    ordinary = state_types - temporary - assets
    if ordinary:
        for user, raw in connection.execute("SELECT game_user_id, state_json FROM player_state"):
            for key, entry in _decode_permanent_state(raw).items():
                if key.split("/", 1)[0] in ordinary:
                    yield user, key, entry
    if temporary:
        placeholders = ",".join("?" for _ in temporary)
        for user, kind, key, raw, version, updated in connection.execute(
            "SELECT game_user_id, state_type, state_key, value_json, version, updated_at "
            f"FROM runtime.log_temporary_state WHERE state_type IN ({placeholders})", tuple(temporary),
        ):
            yield user, _logical_key(kind, key), {
                _ENTRY_VALUE: json.loads(raw), _ENTRY_VERSION: version, _ENTRY_UPDATED: updated,
            }
    for kind in sorted(assets):
        yield from _asset_entries(connection, kind=kind)


def read_saved_spatial_facts(path: str | Path) -> tuple[StoredSpatialFacts, ...]:
    """从只读连接取得存档或备份的持久状态键和位置行存在性。"""
    return tuple(iter_saved_spatial_facts(path))


def iter_saved_spatial_facts(path: str | Path) -> Iterator[StoredSpatialFacts]:
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            connection.execute("BEGIN")
            sorted_ids = (
                (row[0] for row in connection.execute(f"SELECT game_user_id FROM {table} ORDER BY game_user_id"))
                for table in ("player_state", "player_location", "player_space")
            )
            users = (user for user, _ in groupby(merge(*sorted_ids)))
            while batch := tuple(islice(users, 256)):
                yield from _iter_spatial_facts(connection, batch)
    except sqlite3.Error as exc:
        raise DatabaseError("无法读取存档位置记录") from exc


def _read_spatial_facts(
    connection: sqlite3.Connection, users: tuple[str, ...],
) -> tuple[StoredSpatialFacts, ...]:
    return tuple(_iter_spatial_facts(connection, users))


def _iter_spatial_facts(
    connection: sqlite3.Connection, users: tuple[str, ...],
) -> Iterator[StoredSpatialFacts]:
    if not users:
        return
    candidates = "VALUES " + ", ".join("(?)" for _ in users)
    rows = connection.execute(
        f"""
        WITH users(game_user_id) AS ({candidates})
        SELECT users.game_user_id, p.state_json,
               l.game_user_id IS NOT NULL, s.game_user_id IS NOT NULL,
               s.space_type, s.space_id
        FROM users
        LEFT JOIN player_state p USING (game_user_id)
        LEFT JOIN player_location l USING (game_user_id)
        LEFT JOIN player_space s USING (game_user_id)
        ORDER BY users.game_user_id
        """,
        users,
    )
    for user, state, has_location, has_space, space_type, space_id in rows:
        try:
            entries = _decode_permanent_state(state) if state is not None else {}
            state_keys = frozenset(key for key, entry in entries.items() if entry is not None)
        except (DatabaseError, ValueError, TypeError):
            state_keys = None
        yield StoredSpatialFacts(
            user, state_keys, bool(has_location), bool(has_space),
            not has_space or _space_validation_error(space_type, space_id) is None,
        )


def _store_logical_state(
    connection: sqlite3.Connection, game_user_id: str, payload, committed_at: str
) -> None:
    """整体写回 player_state 单行（每人一行）。"""
    current = connection.execute(
        "SELECT version FROM player_state WHERE game_user_id = ?", (game_user_id,)
    ).fetchone()
    next_row_version = (int(current[0]) + 1) if current is not None else 1
    connection.execute(
        "INSERT INTO player_state (game_user_id, state_json, version, updated_at)"
        " VALUES (?, ?, ?, ?) ON CONFLICT(game_user_id) DO UPDATE SET "
        "state_json=excluded.state_json, version=excluded.version, updated_at=excluded.updated_at",
        (
            game_user_id,
            json.dumps(payload, ensure_ascii=False, sort_keys=True),
            next_row_version,
            committed_at,
        ),
    )


class RetentionTableStore:
    """非资产附属表（战报、消息流水）共用的构造与连接。

    两张表同住 database/runtime_log.db，只按 expires_at 清理，不参与资产事务；
    连接只要 WAL / NORMAL / busy_timeout 与行工厂，不挂 ATTACH 与事务状态工厂。
    """

    def __init__(
        self,
        path: Path | str,
        *,
        retention_seconds: int,
        busy_timeout_ms: int = 5000,
    ) -> None:
        self.path = Path(path)
        self.retention_seconds = max(60, int(retention_seconds))
        self.busy_timeout_ms = max(1, int(busy_timeout_ms))
        self._lock = RLock()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(
            self.path,
            timeout=self.busy_timeout_ms / 1000,
        )
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
            with connection:
                yield connection
        finally:
            connection.close()


class SQLiteStateStore:
    """玩家状态、位置与幂等事务的 SQLite 仓储。"""

    def __init__(self, path: Path | str, *, busy_timeout_ms: int = 5000,
                 temporary_path: Path | str | None = None,
                 log_writer: TransactionLogWriter | None = None) -> None:
        self.path = Path(path)
        self.temporary_path = Path(temporary_path) if temporary_path is not None else self.path.with_name("runtime_log.db")
        if self.path.resolve() == self.temporary_path.resolve():
            raise ValueError("存档库与临时库必须使用不同文件")
        self._temporary_state_types = frozenset()
        self._temporary_business_types = frozenset()
        self.busy_timeout_ms = max(1, int(busy_timeout_ms))
        self._log_writer = log_writer
        self._write_lock = RLock()
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("核心数据库已经初始化")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.temporary_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.temporary_path)) as temporary, temporary:
            temporary.executescript("""
                CREATE TABLE IF NOT EXISTS log_temporary_state (
                    game_user_id TEXT NOT NULL, state_type TEXT NOT NULL, state_key TEXT NOT NULL,
                    value_json TEXT NOT NULL, version INTEGER NOT NULL CHECK(version > 0),
                    updated_at TEXT NOT NULL, PRIMARY KEY(game_user_id, state_type, state_key)
                );
                CREATE INDEX IF NOT EXISTS ix_log_temporary_state_type
                ON log_temporary_state(state_type);
                CREATE TABLE IF NOT EXISTS log_temporary_requests (
                    transaction_id TEXT NOT NULL UNIQUE, game_user_id TEXT NOT NULL,
                    request_id TEXT NOT NULL, business_type TEXT NOT NULL, changes_json TEXT NOT NULL,
                    committed_at TEXT NOT NULL, UNIQUE(game_user_id, request_id)
                );
            """)
        with self._write_lock, self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript("""
                                                CREATE TABLE IF NOT EXISTS player_location (
                    game_user_id TEXT PRIMARY KEY,
                    x INTEGER NOT NULL,
                    y INTEGER NOT NULL,
                    version INTEGER NOT NULL CHECK (version > 0),
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS player_space (
                    game_user_id TEXT PRIMARY KEY,
                    space_type TEXT NOT NULL,
                    space_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS player_state (
                game_user_id TEXT PRIMARY KEY,
                state_json TEXT NOT NULL,
                version INTEGER NOT NULL CHECK (version > 0),
                updated_at TEXT NOT NULL
            );
                CREATE INDEX IF NOT EXISTS ix_player_location_xy
                ON player_location(x, y, game_user_id);
                CREATE TABLE IF NOT EXISTS committed_requests (
                    transaction_id TEXT NOT NULL UNIQUE,
                    game_user_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    business_type TEXT NOT NULL,
                    changes_json TEXT NOT NULL,
                    committed_at TEXT NOT NULL,
                    UNIQUE (game_user_id, request_id)
                );
                CREATE INDEX IF NOT EXISTS ix_committed_requests_user
                ON committed_requests(game_user_id);
                CREATE TABLE IF NOT EXISTS shared_entity (
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    entity_name TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    version INTEGER NOT NULL CHECK (version > 0),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (entity_type, entity_id),
                    UNIQUE (entity_type, entity_name)
                );
                CREATE TABLE IF NOT EXISTS shared_member (
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    game_user_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    join_order INTEGER NOT NULL CHECK (join_order > 0),
                    version INTEGER NOT NULL CHECK (version > 0),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (entity_type, entity_id, game_user_id),
                    UNIQUE (entity_type, game_user_id)
                );
                CREATE INDEX IF NOT EXISTS ix_shared_member_entity
                ON shared_member(entity_type, entity_id, join_order, game_user_id);
                """)
            # 列名演进必须先于补列；否则带 PRIMARY KEY 的目标列无法 ADD。
            for table in (
                "player_state",
                "player_location",
                "player_space",
                "shared_member",
            ):
                _rename_legacy_column(connection, table, "user_id", "game_user_id")
            # 老库补缺列（新库由上面的 DDL 一次到位）；只补列，O(1)，不碰任何行。
            _sync_columns(connection, "player_state", _PLAYER_STATE_COLUMNS)
            migrate_asset_rows(connection)
        self._initialized = True

    def register_temporary(self, *, state_types=(), business_types=()) -> None:
        self._require_initialized()
        for kind in (*state_types, *business_types):
            _validate_text(kind, "临时存储类型")
        self._temporary_state_types |= frozenset(state_types)
        self._temporary_business_types |= frozenset(business_types)

    def prune_temporary(self, *, before: datetime) -> int:
        """按更新时间清理临时记录；不读取或改动永久状态与永久请求。"""
        self._require_initialized()
        cutoff = before.astimezone(timezone.utc).isoformat()
        with self._write_lock, sqlite3.connect(self.temporary_path) as connection:
            connection.execute(f"PRAGMA busy_timeout={self.busy_timeout_ms}")
            connection.execute("BEGIN IMMEDIATE")
            removed = 0
            for table, column in (("log_temporary_state", "updated_at"),
                                  ("log_temporary_requests", "committed_at")):
                cursor = connection.execute(
                    f"DELETE FROM {table} WHERE julianday({column}) < julianday(?)", (cutoff,))
                removed += cursor.rowcount
        return removed

    def _receipt_scope(self) -> str:
        """回执作用域：按存档库路径隔离。"""
        try:
            stamp = int(self.path.stat().st_ctime)
        except OSError:
            stamp = 0
        return hashlib.sha1(
            f"{self .path .resolve ()}|{stamp }".encode("utf-8")
        ).hexdigest()[:16]

    def counts(self) -> StorageCounts:
        self._require_initialized()
        with self._connect(reusable=True) as connection:
            state_count = int(
                connection.execute("SELECT COUNT(*) FROM player_state").fetchone()[0]
            )
            location_count = int(
                connection.execute("SELECT COUNT(*) FROM player_location").fetchone()[0]
            )
            transaction_count = int(connection.execute("SELECT COUNT(*) FROM committed_requests").fetchone()[0])
            shared_entity_count = int(
                connection.execute("SELECT COUNT(*) FROM shared_entity").fetchone()[0]
            )
            shared_member_count = int(
                connection.execute("SELECT COUNT(*) FROM shared_member").fetchone()[0]
            )
        return StorageCounts(
            state_count,
            location_count,
            transaction_count,
            shared_entity_count,
            shared_member_count,
        )

    def get_shared_entity(
        self, entity_type: str, entity_id: str
    ) -> SharedEntityRecord | None:
        self._require_initialized()
        _validate_text(entity_type, "entity_type")
        _validate_text(entity_id, "entity_id")
        with self._connect(reusable=True) as connection:
            row = connection.execute(
                """
                SELECT entity_name, value_json, version, updated_at
                FROM shared_entity
                WHERE entity_type = ? AND entity_id = ?
                """,
                (entity_type, entity_id),
            ).fetchone()
        if row is None:
            return None
        value = json.loads(str(row[1]))
        if not isinstance(value, dict):
            raise DatabaseError("共享实体 JSON 根值必须是对象")
        value = _shared_entity_view(value, entity_type, entity_id, str(row[0]))
        return SharedEntityRecord(
            entity_type,
            entity_id,
            freeze_json(value),
            int(row[2]),
            str(row[3]),
        )

    def get_shared_entity_by_name(
        self, entity_type: str, entity_name: str
    ) -> SharedEntityRecord | None:
        self._require_initialized()
        _validate_text(entity_type, "entity_type")
        _validate_text(entity_name, "entity_name")
        with self._connect(reusable=True) as connection:
            row = connection.execute(
                """
                SELECT entity_id, entity_name, value_json, version, updated_at
                FROM shared_entity
                WHERE entity_type = ? AND entity_name = ?
                """,
                (entity_type, entity_name),
            ).fetchone()
        if row is None:
            return None
        value = json.loads(str(row[2]))
        if not isinstance(value, dict):
            raise DatabaseError("共享实体 JSON 根值必须是对象")
        value = _shared_entity_view(value, entity_type, str(row[0]), str(row[1]))
        return SharedEntityRecord(
            entity_type,
            str(row[0]),
            freeze_json(value),
            int(row[3]),
            str(row[4]),
        )

    def list_shared_entities(self, entity_type: str) -> tuple[SharedEntityRecord, ...]:
        self._require_initialized()
        _validate_text(entity_type, "entity_type")
        with self._connect(reusable=True) as connection:
            rows = connection.execute(
                """
                SELECT entity_id, entity_name, value_json, version, updated_at
                FROM shared_entity
                WHERE entity_type = ?
                ORDER BY entity_id
                """,
                (entity_type,),
            ).fetchall()
        result = []
        for row in rows:
            value = json.loads(str(row[2]))
            if not isinstance(value, dict):
                raise DatabaseError("共享实体 JSON 根值必须是对象")
            value = _shared_entity_view(value, entity_type, str(row[0]), str(row[1]))
            result.append(
                SharedEntityRecord(
                    entity_type,
                    str(row[0]),
                    freeze_json(value),
                    int(row[3]),
                    str(row[4]),
                )
            )
        return tuple(result)

    def get_shared_member(
        self, entity_type: str, game_user_id: str
    ) -> SharedMemberRecord | None:
        self._require_initialized()
        _validate_text(entity_type, "entity_type")
        _validate_text(game_user_id, "game_user_id")
        with self._connect(reusable=True) as connection:
            row = connection.execute(
                """
                SELECT entity_id, role, join_order, version, updated_at
                FROM shared_member
                WHERE entity_type = ? AND game_user_id = ?
                """,
                (entity_type, game_user_id),
            ).fetchone()
        return (
            SharedMemberRecord(
                entity_type,
                str(row[0]),
                game_user_id,
                str(row[1]),
                int(row[2]),
                int(row[3]),
                str(row[4]),
            )
            if row is not None
            else None
        )

    def get_shared_members(
        self, entity_type: str, game_user_ids: tuple[str, ...]
    ) -> tuple[SharedMemberRecord, ...]:
        self._require_initialized()
        _validate_text(entity_type, "entity_type")
        if not game_user_ids:
            return ()
        if len(game_user_ids) != len(set(game_user_ids)):
            raise ValueError("game_user_ids不能重复")
        for game_user_id in game_user_ids:
            _validate_text(game_user_id, "game_user_id")
        placeholders = ", ".join("?" for _ in game_user_ids)
        with self._connect(reusable=True) as connection:
            rows = connection.execute(
                f"""
                SELECT entity_id, game_user_id, role, join_order, version, updated_at
                FROM shared_member
                WHERE entity_type = ? AND game_user_id IN ({placeholders })
                """,
                (entity_type, *game_user_ids),
            ).fetchall()
        return tuple(
            SharedMemberRecord(
                entity_type,
                str(row[0]),
                str(row[1]),
                str(row[2]),
                int(row[3]),
                int(row[4]),
                str(row[5]),
            )
            for row in rows
        )

    def list_shared_members(
        self, entity_type: str, entity_id: str
    ) -> tuple[SharedMemberRecord, ...]:
        self._require_initialized()
        _validate_text(entity_type, "entity_type")
        _validate_text(entity_id, "entity_id")
        with self._connect(reusable=True) as connection:
            rows = connection.execute(
                """
                SELECT game_user_id, role, join_order, version, updated_at
                FROM shared_member
                WHERE entity_type = ? AND entity_id = ?
                ORDER BY join_order, game_user_id
                """,
                (entity_type, entity_id),
            ).fetchall()
        return tuple(
            SharedMemberRecord(
                entity_type,
                entity_id,
                str(row[0]),
                str(row[1]),
                int(row[2]),
                int(row[3]),
                str(row[4]),
            )
            for row in rows
        )

    def get(self, address: StateAddress) -> StateSnapshot | None:
        self._require_initialized()
        _validate_address(address)
        with self._connect(reusable=True) as connection:
            entry = _read_state_entry(connection, address)
        if entry is None:
            return None
        return StateSnapshot(
            address,
            freeze_json(entry[_ENTRY_VALUE]),
            int(entry[_ENTRY_VERSION]),
            str(entry[_ENTRY_UPDATED]),
        )

    def count_weapon_instances(self, owner: str) -> int:
        self._require_initialized()
        with self._connect(reusable=True) as connection:
            return int(connection.execute(
                "SELECT COUNT(*) FROM asset_state WHERE game_user_id = ? AND state_type = 'weapon_instance'",
                (owner,),
            ).fetchone()[0])

    def first_weapon_instance(self, owner: str, exclude: str) -> str | None:
        self._require_initialized()
        with self._connect(reusable=True) as connection:
            row = connection.execute(
                "SELECT state_key FROM asset_state WHERE game_user_id = ? AND state_type = 'weapon_instance' "
                "AND state_key != ? ORDER BY state_key LIMIT 1", (owner, exclude),
            ).fetchone()
        return row[0] if row else None

    def find_weapon_instances(self, owner: str, token: str, limit: int = -1):
        self._require_initialized()
        columns = "SELECT state_key, value_json, version, updated_at FROM asset_state "
        by_owner = "WHERE game_user_id = ? AND state_type = 'weapon_instance' AND "
        if token.isascii() and (token.isdigit() or (
            token.startswith("WP") and len(token) == 6 and token[2:].isdigit()
        )):
            condition = "json_extract(value_json, '$.编号') = ?"
        elif token.startswith("weapon-"):
            condition = "state_key = ?"
        else:
            condition = "json_extract(value_json, '$.名称') = ?"
        with self._connect(reusable=True) as connection:
            rows = connection.execute(
                columns + by_owner + condition + " ORDER BY state_key LIMIT ?", (owner, token, limit),
            ).fetchall()
        return tuple(StateSnapshot(StateAddress(owner, "weapon_instance", key), freeze_json(json.loads(raw)),
                                   version, updated) for key, raw, version, updated in rows)

    def weapon_inventory_page(
        self, owner: str, offset: int, limit: int, equipped_first: bool, content_descending: bool,
    ) -> tuple[str, int, tuple[StateSnapshot, ...]]:
        self._require_initialized()
        direction = "DESC" if content_descending else "ASC"
        index = "ix_weapon_instance_content_desc" if content_descending else "ix_weapon_instance_content"
        content_order = f"json_extract(value_json, '$.编号') {direction}, state_key"
        with self._connect(reusable=True) as connection:
            connection.execute("SAVEPOINT read_weapon_page")
            try:
                slot = _read_state_entry(connection, StateAddress(owner, "weapon_slot", "main"))
                equipped = slot[_ENTRY_VALUE]["装备"] if slot else ""
                total = connection.execute(
                    "SELECT COUNT(*) FROM asset_state WHERE game_user_id = ? AND state_type = 'weapon_instance'",
                    (owner,),
                ).fetchone()[0]
                rows = []
                has_equipped = equipped_first and bool(equipped)
                if has_equipped and offset == 0 and limit:
                    row = connection.execute(
                        "SELECT state_key, value_json, version, updated_at FROM asset_state "
                        "WHERE game_user_id=? AND state_type='weapon_instance' AND state_key=?",
                        (owner, equipped),
                    ).fetchone()
                    if row is not None:
                        rows.append(row)
                        limit -= 1
                if limit:
                    exclusion = " AND state_key != ?" if has_equipped else ""
                    parameters = (owner, equipped) if has_equipped else (owner,)
                    rows.extend(connection.execute(
                        f"SELECT state_key, value_json, version, updated_at FROM asset_state INDEXED BY {index} "
                        "WHERE game_user_id=? AND state_type='weapon_instance'"
                        + exclusion + " ORDER BY " + content_order + " LIMIT ? OFFSET ?",
                        (*parameters, limit, max(0, offset - int(has_equipped))),
                    ))
            finally:
                connection.execute("RELEASE read_weapon_page")
        entries = tuple(
            StateSnapshot(StateAddress(owner, "weapon_instance", key),
                          freeze_json(json.loads(raw)), version, updated)
            for key, raw, version, updated in rows
        )
        return equipped, total, entries

    def list_state_values(
        self, state_type: str, state_key: str
    ) -> tuple[tuple[str, object], ...]:
        """按逻辑键扫全部玩家，返回 (game_user_id, value)；只供全服姓名索引这类查询。"""
        self._require_initialized()
        _validate_text(state_type, "state_type")
        _validate_text(state_key, "state_key")
        logical = _logical_key(state_type, state_key)
        with self._connect(reusable=True) as connection:
            if state_type in ASSET_TYPES:
                rows = _asset_entries(connection, kind=state_type, key=state_key)
            else:
                rows = _selected_state_rows(connection, frozenset((state_type,)))
            return tuple(
                (str(user), freeze_json(entry[_ENTRY_VALUE]))
                for user, key, entry in rows if key == logical and _ENTRY_VALUE in entry
            )

    def player_state_batch(
        self, state_type: str, state_key: str, after: str, limit: int,
    ) -> tuple[str | None, tuple[StateSnapshot, ...]]:
        """按玩家主键推进常规状态巡检，每次释放读连接。"""
        self._require_initialized()
        logical = _logical_key(state_type, state_key)
        if state_type in self._temporary_state_types or state_type in ASSET_TYPES:
            raise ValueError("此巡检只读取常规玩家状态")
        snapshots = []
        cursor = None
        with self._connect() as connection:
            for owner, raw in connection.execute(
                "SELECT game_user_id, state_json FROM player_state "
                "WHERE game_user_id > ? ORDER BY game_user_id LIMIT ?", (after, limit),
            ):
                cursor = owner
                entry = _decode_permanent_state(raw).get(logical)
                if entry is not None:
                    snapshots.append(StateSnapshot(
                        StateAddress(owner, state_type, state_key),
                        freeze_json(entry[_ENTRY_VALUE]), int(entry[_ENTRY_VERSION]),
                        str(entry[_ENTRY_UPDATED]),
                    ))
        return cursor, tuple(snapshots)

    def scan_state_types(self, state_types: tuple[str, ...]) -> tuple[StateSnapshot, ...]:
        """单次读取全服状态，只交出调用方指定的逻辑类型。"""
        self._require_initialized()
        for kind in state_types:
            _validate_text(kind, "state_type")
        selected = frozenset(state_types)
        with self._connect(reusable=True) as connection:
            connection.execute("SAVEPOINT scan_states")
            try:
                snapshots = []
                for user, logical, entry in _selected_state_rows(connection, selected):
                    kind, key = logical.split("/", 1)
                    snapshots.append(StateSnapshot(
                        StateAddress(str(user), kind, key), freeze_json(entry[_ENTRY_VALUE]),
                        int(entry[_ENTRY_VERSION]), str(entry[_ENTRY_UPDATED]),
                    ))
                return tuple(snapshots)
            finally:
                connection.execute("RELEASE scan_states")

    def list_for_user(
        self, game_user_id: str, state_type: str | None = None
    ) -> tuple[StateSnapshot, ...]:
        self._require_initialized()
        _validate_text(game_user_id, "game_user_id")
        if state_type is not None:
            _validate_text(state_type, "state_type")
        with self._connect(reusable=True) as connection:
            connection.execute("SAVEPOINT read_user_states")
            try:
                entries = _load_logical_state(connection, game_user_id, state_type)
            finally:
                connection.execute("RELEASE read_user_states")
        snapshots: list[StateSnapshot] = []
        for key in sorted(entries, key=lambda name: tuple(name.split("/", 1))):
            key_type, key_name = key.split("/", 1)
            if state_type is not None and key_type != state_type:
                continue
            entry = entries[key]
            snapshots.append(
                StateSnapshot(
                    StateAddress(game_user_id, key_type, key_name),
                    freeze_json(entry[_ENTRY_VALUE]),
                    int(entry[_ENTRY_VERSION]),
                    str(entry[_ENTRY_UPDATED]),
                )
            )
        return tuple(snapshots)

    def get_many(
        self, addresses: tuple[StateAddress, ...]
    ) -> tuple[StateSnapshot, ...]:
        self._require_initialized()
        if not addresses:
            return ()
        for address in addresses:
            _validate_address(address)
        if len(addresses) != len(
            {(item.game_user_id, item.state_type, item.state_key) for item in addresses}
        ):
            raise ValueError("批量状态地址不能重复")
        snapshots = []
        with self._connect(reusable=True) as connection:
            connection.execute("SAVEPOINT read_states")
            try:
                blobs = {}
                for address in addresses:
                    kind = address.state_type
                    if kind in ASSET_TYPES or kind in connection.temporary_state_types:
                        entry = _read_state_entry(connection, address)
                    else:
                        owner = address.game_user_id
                        if owner not in blobs:
                            blobs[owner] = _load_logical_state(connection, owner, kind)
                        entry = blobs[owner].get(_logical_key(kind, address.state_key))
                    if entry is not None:
                        snapshots.append(StateSnapshot(
                            address, freeze_json(entry[_ENTRY_VALUE]),
                            int(entry[_ENTRY_VERSION]), str(entry[_ENTRY_UPDATED]),
                        ))
            finally:
                connection.execute("RELEASE read_states")
        return tuple(snapshots)

    def get_location(self, game_user_id: str) -> LocationRecord | None:
        self._require_initialized()
        _validate_text(game_user_id, "game_user_id")
        with self._connect(reusable=True) as connection:
            row = connection.execute(
                """
                SELECT p.x, p.y, p.version, p.updated_at,
                       COALESCE(s.space_type, '地表'), COALESCE(s.space_id, '')
                FROM player_location AS p
                LEFT JOIN player_space AS s ON s.game_user_id = p.game_user_id
                WHERE p.game_user_id = ?
                """,
                (game_user_id,),
            ).fetchone()
        if row is None:
            return None
        return LocationRecord(
            game_user_id,
            (int(row[0]), int(row[1])),
            int(row[2]),
            str(row[3]),
            str(row[4]),
            str(row[5]),
        )

    def get_locations(
        self, game_user_ids: tuple[str, ...]
    ) -> tuple[LocationRecord, ...]:
        """批量读一批人的地表位置：一条连接读完，缺行的人不出现（顺序同输入）。"""

        self._require_initialized()
        if not game_user_ids:
            return ()
        for game_user_id in game_user_ids:
            _validate_text(game_user_id, "game_user_id")
        unique = tuple(dict.fromkeys(game_user_ids))
        found: dict[str, LocationRecord] = {}
        with self._connect(reusable=True) as connection:
            for chunk in _chunks(unique, 300):
                placeholders = ", ".join("?" for _ in chunk)
                rows = connection.execute(
                    f"""
                    SELECT p.game_user_id, p.x, p.y, p.version, p.updated_at,
                           COALESCE(s.space_type, '地表'), COALESCE(s.space_id, '')
                    FROM player_location AS p
                    LEFT JOIN player_space AS s ON s.game_user_id = p.game_user_id
                    WHERE p.game_user_id IN ({placeholders })
                    """,
                    chunk,
                ).fetchall()
                for row in rows:
                    found[str(row[0])] = LocationRecord(
                        str(row[0]),
                        (int(row[1]), int(row[2])),
                        int(row[3]),
                        str(row[4]),
                        str(row[5]),
                        str(row[6]),
                    )
        return tuple(
            found[game_user_id] for game_user_id in unique if game_user_id in found
        )

    def nearby_locations(
        self,
        *,
        origin_xy: tuple[int, int],
        space_type: str,
        space_id: str,
        radius_meters: int,
        cell_size_meters: int,
        limit: int,
        exclude_game_user_id: str,
    ) -> tuple[NearbyLocationRecord, ...]:
        self._require_initialized()
        origin_x, origin_y = _validate_xy(origin_xy)
        _validate_space(space_type, space_id)
        _validate_text(exclude_game_user_id, "exclude_game_user_id")
        for value, label in (
            (radius_meters, "radius_meters"),
            (cell_size_meters, "cell_size_meters"),
            (limit, "limit"),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{label } 必须是正整数")
        cell_radius = (radius_meters + cell_size_meters - 1) // cell_size_meters
        radius_squared = radius_meters * radius_meters
        cells = sorted(
            (
                (
                    (dx * dx + dy * dy) * cell_size_meters * cell_size_meters,
                    origin_x + dx,
                    origin_y + dy,
                )
                for dx in range(-cell_radius, cell_radius + 1)
                for dy in range(-cell_radius, cell_radius + 1)
                if (dx * dx + dy * dy) * cell_size_meters * cell_size_meters
                <= radius_squared
            ),
            key=lambda value: (value[0], value[1], value[2]),
        )
        result: list[NearbyLocationRecord] = []
        with self._connect(reusable=True) as connection:
            for distance_squared, x, y in cells:
                remaining = limit - len(result)
                if remaining == 0:
                    break
                rows = connection.execute(
                    """
                    SELECT p.game_user_id,
                           COALESCE(s.space_type, '地表'), COALESCE(s.space_id, '')
                    FROM player_location AS p
                    LEFT JOIN player_space AS s ON s.game_user_id = p.game_user_id
                    WHERE p.x = ? AND p.y = ? AND p.game_user_id <> ?
                      AND COALESCE(s.space_type, '地表') = ?
                      AND COALESCE(s.space_id, '') = ?
                    ORDER BY p.game_user_id
                    LIMIT ?
                    """,
                    (x, y, exclude_game_user_id, space_type, space_id, remaining),
                ).fetchall()
                result.extend(
                    NearbyLocationRecord(
                        game_user_id=str(row[0]),
                        xy=(x, y),
                        horizontal_distance_squared_meters=distance_squared,
                        space_type=str(row[1]),
                        space_id=str(row[2]),
                    )
                    for row in rows
                )
        return tuple(result)

    def space_locations(
        self,
        *,
        space_type: str,
        space_id: str,
        limit: int,
        exclude_game_user_id: str,
    ) -> tuple[NearbyLocationRecord, ...]:
        self._require_initialized()
        _validate_space(space_type, space_id)
        _validate_text(exclude_game_user_id, "exclude_game_user_id")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit 必须是正整数")
        with self._connect(reusable=True) as connection:
            rows = connection.execute(
                """
                SELECT p.game_user_id, p.x, p.y,
                       COALESCE(s.space_type, '地表'), COALESCE(s.space_id, '')
                FROM player_location AS p
                LEFT JOIN player_space AS s ON s.game_user_id = p.game_user_id
                WHERE p.game_user_id <> ?
                  AND COALESCE(s.space_type, '地表') = ?
                  AND COALESCE(s.space_id, '') = ?
                ORDER BY p.game_user_id
                LIMIT ?
                """,
                (exclude_game_user_id, space_type, space_id, limit),
            ).fetchall()
        return tuple(
            NearbyLocationRecord(
                str(row[0]),
                (int(row[1]), int(row[2])),
                0,
                str(row[3]),
                str(row[4]),
            )
            for row in rows
        )

    def committed_payloads(self, game_user_id: str | None = None) -> tuple[Mapping[str, object], ...]:
        """读取仍存在的请求事实；临时请求随临时库清理而失效。"""
        self._require_initialized()
        rows = []
        with self._connect(reusable=True) as connection:
            for table in _REQUEST_TABLES:
                query = f"SELECT changes_json FROM {table}"
                parameters = ()
                if game_user_id is not None:
                    query += " WHERE game_user_id = ?"
                    parameters = (game_user_id,)
                rows.extend(connection.execute(query, parameters).fetchall())
        return tuple(freeze_json(json.loads(_unpack_json(row[0]))["payload"]) for row in rows)

    def committed_payload_batch(
        self, *, temporary: bool, after: int, limit: int,
    ) -> tuple[int, tuple[Mapping[str, object], ...]]:
        self._require_initialized()
        table = _TEMPORARY_REQUEST_TABLE if temporary else _PERMANENT_REQUEST_TABLE
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT rowid, changes_json FROM {table} WHERE rowid > ? ORDER BY rowid LIMIT ?",
                (after, limit),
            ).fetchall()
        payloads = tuple(freeze_json(json.loads(_unpack_json(raw))["payload"]) for _, raw in rows)
        return (rows[-1][0] if rows else after), payloads

    def committed_transaction(
        self, game_user_id: str, request_id: str
    ) -> CommittedTransaction | None:
        """只读取得与资产同时提交的请求事实。"""

        self._require_initialized()
        with self._connect(reusable=True) as connection:
            row = _read_request_on(connection, game_user_id, request_id)
        if row is None:
            return None
        stored = json.loads(_unpack_json(row[2]))
        payload = stored.get("payload")
        if not isinstance(payload, dict):
            raise DatabaseError("已提交事务缺少对象载荷")
        return CommittedTransaction(
            _replayed_receipt(game_user_id, request_id, row, stored), freeze_json(payload)
        )

    def commit(
        self, command: TransactionCommand, planner=None,
        validator: TransactionValidator | None = None,
        *,
        observe_write_wait: Callable[[int], None] | None = None,
    ) -> TransactionReceipt:
        self._require_initialized()
        _validate_command(command)
        # 指纹与落库共用同一份「共享实体规范化正文」，见 `_command_json`。
        entity_storages: dict[tuple[str, str], Mapping[str, object]] = {}
        fingerprint = _command_json(command, entity_storages)
        transaction_id = uuid4().hex
        committed_at = _now()
        wait_started = perf_counter_ns() if observe_write_wait is not None else 0
        with self._write_lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                if observe_write_wait is not None:
                    observe_write_wait(perf_counter_ns() - wait_started)
                existing = _read_request_on(connection, command.game_user_id, command.request_id)
                if existing is not None:
                    stored = json.loads(_unpack_json(existing[2]))
                    if stored.get("command") != fingerprint:
                        raise IdempotencyConflictError("request_id 已提交过不同事务")
                    connection.execute("COMMIT")
                    return _replayed_receipt(
                        command.game_user_id, command.request_id, existing, stored
                    )

                if command.expires_at is not None and datetime.now(timezone.utc) >= command.expires_at:
                    raise StateConflictError("事务确认已过期")

                operations = command.operations
                def read_spatial_facts(users: tuple[str, ...]) -> tuple[StoredSpatialFacts, ...]:
                    return _read_spatial_facts(connection, users)

                if validator is not None:
                    validator(command, operations, read_spatial_facts, False)
                if planner is not None:
                    read_cache = {}
                    def read(address: StateAddress) -> StateSnapshot | None:
                        if address not in read_cache:
                            read_cache[address] = _read_state_entry(connection, address)
                        entry = read_cache[address]
                        if entry is None:
                            return None
                        return StateSnapshot(address, freeze_json(entry[_ENTRY_VALUE]),
                                             int(entry[_ENTRY_VERSION]), str(entry[_ENTRY_UPDATED]))
                    operations = planner(command, read)
                    from dataclasses import replace
                    _validate_command(replace(command, operations=operations))
                    if validator is not None and operations != command.operations:
                        validator(command, operations, read_spatial_facts, False)
                changes: list[MutationChange] = []
                player_updates = {}
                for operation in operations:
                    if isinstance(operation, StateMutation):
                        changes.append(
                            _apply_mutation(connection, operation, committed_at, player_updates)
                        )
                    elif isinstance(operation, LocationMutation):
                        changes.append(
                            _apply_location_mutation(
                                connection, operation, committed_at
                            )
                        )
                    elif isinstance(operation, SharedEntityMutation):
                        changes.append(
                            _apply_shared_entity_mutation(
                                connection,
                                operation,
                                committed_at,
                                entity_storages.get(
                                    (operation.entity_type, operation.entity_id)
                                ),
                            )
                        )
                    elif isinstance(operation, SharedMemberMutation):
                        changes.append(
                            _apply_shared_member_mutation(
                                connection, operation, committed_at
                            )
                        )
                    else:
                        raise ValueError("未知事务操作")
                for owner, entries in player_updates.items():
                    _store_logical_state(connection, owner, entries, committed_at)
                for owner in {
                    op.game_user_id for op in operations
                    if isinstance(op, StateMutation)
                    and op.state_type in {"weapon_instance", "weapon_slot"} and not op.check_only
                }:
                    _validate_weapon_reference(connection, owner)
                if validator is not None:
                    validator(command, operations, read_spatial_facts, True)
                changes_json = {
                    "command": fingerprint,
                    "payload": _json_value(command.payload),
                    "changes": [_change_json(change) for change in changes],
                }
                # 这三部分都已经过 `_json_value`（`_command_json` / `_shared_entity_storage`
                # 内含），`changes` 全是标量，所以直接编码；再走一趟规范化只是把同一棵
                # 58 万字符的树又爬一遍。
                packed = _pack_json(_encode_ready(changes_json))
                _write_request_on(connection, transaction_id, command, packed, committed_at)
                connection.execute("COMMIT")
            except Exception:
                connection.execute("ROLLBACK")
                raise
        # 展示流水不参与资产的成功判定。失败不能把已提交请求伪装成未成功。
        if self._log_writer is not None:
            try:
                self._log_writer(
                    self._receipt_scope(), transaction_id, command.game_user_id,
                    command.request_id, command.business_type, packed, committed_at,
                )
            except Exception:
                from launch.log import logger

                logger.exception("事务已提交，展示流水写入失败：{}", transaction_id)
        return TransactionReceipt(
            transaction_id=transaction_id,
            game_user_id=command.game_user_id,
            request_id=command.request_id,
            business_type=command.business_type,
            committed_at=committed_at,
            replayed=False,
            changes=tuple(changes),
        )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("核心数据库尚未初始化")

    @contextmanager
    def _connect(self, *, reusable: bool = False) -> Iterator[sqlite3.Connection]:
        """获取数据库连接。

        请求范围内按库路径与线程复用只读连接，范围结束即关闭；写入与建表使用独立新连接。
        """

        cache = _REQUEST_CONNECTIONS.get() if reusable else None
        if cache is not None:
            entry = cache.acquire(
                (str(self.path), str(self.temporary_path), self._temporary_state_types,
                 self._temporary_business_types, self.busy_timeout_ms, threading.get_ident()),
                lambda: self._new_connection(shared=True),
            )
            if entry is not None:
                with entry.hold() as connection:
                    yield connection
                return
        connection = self._new_connection()
        try:
            yield connection
        finally:
            connection.close()

    def _new_connection(self, *, shared: bool = False) -> sqlite3.Connection:
        """建一条连接并设好本服务的固定参数。

        `shared=True` 只给请求范围内的复用连接用：它由线程甲建、可能由线程乙收尾关闭，
        因此放开 `check_same_thread`；「同一时刻只有一条线程用它」由缓存键保证。
        """

        connection = sqlite3.connect(
            self.path,
            timeout=self.busy_timeout_ms / 1000,
            check_same_thread=not shared,
            factory=_StateConnection,
        )
        connection.row_factory = sqlite3.Row
        connection.temporary_state_types = self._temporary_state_types
        connection.temporary_business_types = self._temporary_business_types
        connection.execute("ATTACH DATABASE ? AS runtime", (str(self.temporary_path),))
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute(f"PRAGMA busy_timeout={self .busy_timeout_ms }")
        return connection


def _apply_temporary_mutation(connection, mutation, committed_at):
    key = (mutation.game_user_id, mutation.state_type, mutation.state_key)
    row = connection.execute(
        "SELECT value_json, version FROM runtime.log_temporary_state "
        "WHERE game_user_id = ? AND state_type = ? AND state_key = ?", key,
    ).fetchone()
    version = row[1] if row is not None else 0
    if version != mutation.expected_version:
        raise StateConflictError("临时状态版本冲突")
    if mutation.check_only:
        value = json.loads(row[0]) if row is not None else None
        if _encode(value) != _encode(mutation.value):
            raise StateConflictError("临时状态事实冲突")
        action, next_version = "check", version or None
    elif mutation.value is None:
        if row is None:
            raise StateConflictError("不能删除不存在的临时状态")
        connection.execute("DELETE FROM runtime.log_temporary_state WHERE game_user_id = ? AND state_type = ? AND state_key = ?", key)
        action, next_version = "delete", None
    else:
        next_version = version + 1
        connection.execute(
            "INSERT INTO runtime.log_temporary_state (game_user_id, state_type, state_key, value_json, version, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(game_user_id, state_type, state_key) DO UPDATE SET "
            "value_json=excluded.value_json, version=excluded.version, updated_at=excluded.updated_at",
            (*key, _encode(mutation.value), next_version, committed_at),
        )
        action = "update" if row is not None else "insert"
    return MutationChange("temporary_state", *key, action, version or None, next_version)


def _validate_weapon_reference(connection, owner: str) -> None:
    slot = _read_state_entry(connection, StateAddress(owner, "weapon_slot", "main"))
    if slot is not None:
        uid = slot[_ENTRY_VALUE].get("装备")
        if uid and connection.execute(
            "SELECT 1 FROM asset_state WHERE game_user_id = ? AND state_type = 'weapon_instance' AND state_key = ?",
            (owner, uid),
        ).fetchone():
            return
    raise StateConflictError("武器装备引用必须指向本人实例")


def _apply_mutation(
    connection: sqlite3.Connection,
    mutation: StateMutation,
    committed_at: str,
    player_updates: dict,
) -> MutationChange:
    if mutation.state_type in connection.temporary_state_types:
        return _apply_temporary_mutation(connection, mutation, committed_at)
    address = StateAddress(mutation.game_user_id, mutation.state_type, mutation.state_key)
    if mutation.state_type == "weapon":
        raise DatabaseError("武器实例必须按单件存储")
    is_asset = mutation.state_type in ASSET_TYPES
    key = _logical_key(mutation.state_type, mutation.state_key)
    if is_asset:
        entry = _read_state_entry(connection, address)
    else:
        entries = player_updates.get(mutation.game_user_id)
        if entries is None:
            entries = _load_logical_state(connection, mutation.game_user_id, mutation.state_type)
        entry = entries.get(key)
    current_version = int(entry[_ENTRY_VERSION]) if entry is not None else 0
    if current_version != mutation.expected_version:
        raise StateConflictError(
            f"状态版本冲突:{mutation .state_type }/{mutation .state_key } "
            f"期望 {mutation .expected_version },实际 {current_version }"
        )
    if mutation.check_only:
        current_value = entry[_ENTRY_VALUE] if entry is not None else None
        if _encode(current_value) != _encode(mutation.value):
            raise StateConflictError("状态事实冲突")
        return MutationChange("player_state", mutation.game_user_id, mutation.state_type,
                              mutation.state_key, "check", current_version or None, current_version or None)
    if mutation.insert_version != 1 and (
        mutation.state_type != "weapon_instance" or mutation.expected_version != 0
        or mutation.value is None or isinstance(mutation.insert_version, bool)
        or not isinstance(mutation.insert_version, int) or mutation.insert_version < 1
    ):
        raise DatabaseError("武器转入版本无效")
    if is_asset:
        address_key = (address.game_user_id, address.state_type, address.state_key)
        if mutation.value is None:
            if entry is None:
                raise StateConflictError("不能删除不存在的资产")
            connection.execute(
                "DELETE FROM asset_state WHERE game_user_id = ? AND state_type = ? AND state_key = ?",
                address_key,
            )
            action, next_version = "delete", None
        else:
            next_version = current_version + 1 if entry is not None else mutation.insert_version
            try:
                connection.execute(
                    "INSERT INTO asset_state VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(game_user_id, state_type, state_key) DO UPDATE SET "
                    "value_json=excluded.value_json, version=excluded.version, updated_at=excluded.updated_at",
                    (*address_key, _encode(mutation.value), next_version, committed_at),
                )
            except sqlite3.IntegrityError as exc:
                raise StateConflictError("资产唯一键或存储约束冲突") from exc
            action = "update" if entry is not None else "insert"
        return MutationChange("player_state", *address_key, action, current_version or None, next_version)
    if mutation.value is None:
        if entry is None:
            raise StateConflictError("不能删除不存在的状态")
        entries.pop(key)
        player_updates[mutation.game_user_id] = entries
        return MutationChange(
            "player_state",
            mutation.game_user_id,
            mutation.state_type,
            mutation.state_key,
            "delete",
            current_version,
            None,
        )
    next_version = current_version + 1
    entries[key] = {
        _ENTRY_VALUE: json.loads(_encode(mutation.value)),
        _ENTRY_VERSION: next_version,
        _ENTRY_UPDATED: committed_at,
    }
    player_updates[mutation.game_user_id] = entries
    return MutationChange(
        "player_state",
        mutation.game_user_id,
        mutation.state_type,
        mutation.state_key,
        "insert" if entry is None else "update",
        current_version or None,
        next_version,
    )


def _apply_location_mutation(
    connection: sqlite3.Connection,
    mutation: LocationMutation,
    committed_at: str,
) -> MutationChange:
    row = connection.execute(
        "SELECT p.version, p.x, p.y, COALESCE(s.space_type, '地表'), COALESCE(s.space_id, '') "
        "FROM player_location AS p LEFT JOIN player_space AS s "
        "ON s.game_user_id = p.game_user_id WHERE p.game_user_id = ?",
        (mutation.game_user_id,),
    ).fetchone()
    current_version = int(row[0]) if row is not None else 0
    if current_version != mutation.expected_version:
        raise StateConflictError(
            f"位置版本冲突:期望 {mutation .expected_version },实际 {current_version }"
        )
    if mutation.check_only:
        actual = None if row is None else (
            (int(row[1]), int(row[2])), str(row[3]), str(row[4])
        )
        expected = None if mutation.xy is None else (
            _validate_xy(mutation.xy), mutation.space_type, mutation.space_id
        )
        if actual != expected:
            raise StateConflictError("位置事实冲突")
        return MutationChange(
            "player_location", mutation.game_user_id, "location", "main",
            "check", current_version or None, current_version or None,
        )
    if mutation.xy is None:
        if row is None:
            raise StateConflictError("不能删除不存在的位置")
        connection.execute(
            "DELETE FROM player_location WHERE game_user_id = ?",
            (mutation.game_user_id,),
        )
        connection.execute(
            "DELETE FROM player_space WHERE game_user_id = ?", (mutation.game_user_id,)
        )
        return MutationChange(
            "player_location",
            mutation.game_user_id,
            "location",
            "main",
            "delete",
            current_version,
            None,
        )

    x, y = _validate_xy(mutation.xy)
    next_version = current_version + 1
    if row is None:
        connection.execute(
            """
            INSERT INTO player_location (game_user_id, x, y, version, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (mutation.game_user_id, x, y, next_version, committed_at),
        )
        operation = "insert"
    else:
        connection.execute(
            """
            UPDATE player_location
            SET x = ?, y = ?, version = ?, updated_at = ?
            WHERE game_user_id = ?
            """,
            (x, y, next_version, committed_at, mutation.game_user_id),
        )
        operation = "update"
    space_type = str(mutation.space_type or "").strip()
    space_id = str(mutation.space_id or "").strip()
    _validate_space(space_type, space_id)
    connection.execute(
        """
        INSERT INTO player_space (game_user_id, space_type, space_id)
        VALUES (?, ?, ?)
        ON CONFLICT(game_user_id) DO UPDATE SET
            space_type = excluded.space_type,
            space_id = excluded.space_id
        """,
        (mutation.game_user_id, space_type, space_id),
    )
    return MutationChange(
        "player_location",
        mutation.game_user_id,
        "location",
        "main",
        operation,
        current_version or None,
        next_version,
    )


def _apply_shared_entity_mutation(
    connection: sqlite3.Connection,
    mutation: SharedEntityMutation,
    committed_at: str,
    storage: Mapping[str, object] | None = None,
) -> MutationChange:
    """`storage` 是已经规范化过的正文（由 `_command_json` 顺带算出），给了就不重算。"""
    _validate_text(mutation.entity_type, "entity_type")
    _validate_text(mutation.entity_id, "entity_id")
    row = connection.execute(
        """
        SELECT version, value_json
        FROM shared_entity
        WHERE entity_type = ? AND entity_id = ?
        """,
        (mutation.entity_type, mutation.entity_id),
    ).fetchone()
    current_version = int(row[0]) if row is not None else 0
    if current_version != mutation.expected_version:
        raise StateConflictError("共享实体版本冲突")
    if mutation.check_only:
        expected_value = storage if storage is not None else (
            _shared_entity_storage(mutation.entity_type, mutation.entity_id, mutation.value)
            if mutation.value is not None else None
        )
        actual_value = json.loads(str(row[1])) if row is not None else None
        if _encode(actual_value) != _encode(expected_value):
            raise StateConflictError("共享实体事实冲突")
        return MutationChange("shared_entity", mutation.entity_id, mutation.entity_type,
                              "main", "check", current_version or None, current_version or None)
    if mutation.value is None:
        if row is None:
            raise StateConflictError("不能删除不存在的共享实体")
        connection.execute(
            "DELETE FROM shared_entity WHERE entity_type = ? AND entity_id = ?",
            (mutation.entity_type, mutation.entity_id),
        )
        return MutationChange(
            "shared_entity",
            mutation.entity_id,
            mutation.entity_type,
            "main",
            "delete",
            current_version,
            None,
        )
    name = str(mutation.value.get("名称") or "").strip()
    if not name:
        raise ValueError("共享实体必须包含非空名称")
    encoded = _encode_ready(
        storage
        if storage is not None
        else _shared_entity_storage(
            mutation.entity_type, mutation.entity_id, mutation.value
        )
    )
    next_version = current_version + 1
    try:
        if row is None:
            connection.execute(
                """
                INSERT INTO shared_entity (
                    entity_type, entity_id, entity_name, value_json, version, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    mutation.entity_type,
                    mutation.entity_id,
                    name,
                    encoded,
                    next_version,
                    committed_at,
                ),
            )
            operation = "insert"
        else:
            connection.execute(
                """
                UPDATE shared_entity
                SET entity_name = ?, value_json = ?, version = ?, updated_at = ?
                WHERE entity_type = ? AND entity_id = ?
                """,
                (
                    name,
                    encoded,
                    next_version,
                    committed_at,
                    mutation.entity_type,
                    mutation.entity_id,
                ),
            )
            operation = "update"
    except sqlite3.IntegrityError as exc:
        raise SharedConstraintError("共享实体名称已经存在") from exc
    return MutationChange(
        "shared_entity",
        mutation.entity_id,
        mutation.entity_type,
        "main",
        operation,
        current_version or None,
        next_version,
    )


def _apply_shared_member_mutation(
    connection: sqlite3.Connection,
    mutation: SharedMemberMutation,
    committed_at: str,
) -> MutationChange:
    _validate_text(mutation.entity_type, "entity_type")
    _validate_text(mutation.game_user_id, "game_user_id")
    existing = connection.execute(
        """
        SELECT entity_id, version
        FROM shared_member
        WHERE entity_type = ? AND game_user_id = ?
        """,
        (mutation.entity_type, mutation.game_user_id),
    ).fetchone()
    current_version = int(existing[1]) if existing is not None else 0
    if current_version != mutation.expected_version:
        raise StateConflictError("共享成员版本冲突")
    if mutation.check_only:
        if (str(existing[0]) if existing is not None else None) != mutation.entity_id:
            raise StateConflictError("共享成员归属冲突")
        return MutationChange("shared_member", mutation.game_user_id, mutation.entity_type,
                              mutation.entity_id or "", "check", current_version, current_version)
    if mutation.entity_id is None:
        if existing is None:
            raise StateConflictError("不能删除不存在的共享成员")
        connection.execute(
            "DELETE FROM shared_member WHERE entity_type = ? AND game_user_id = ?",
            (mutation.entity_type, mutation.game_user_id),
        )
        return MutationChange(
            "shared_member",
            mutation.game_user_id,
            mutation.entity_type,
            str(existing[0]),
            "delete",
            current_version,
            None,
        )
    _validate_text(mutation.entity_id, "entity_id")
    _validate_text(mutation.role, "role")
    if isinstance(mutation.join_order, bool) or mutation.join_order < 1:
        raise ValueError("join_order必须是正整数")
    next_version = current_version + 1
    try:
        if existing is None:
            connection.execute(
                """
                INSERT INTO shared_member (
                    entity_type, entity_id, game_user_id, role, join_order, version, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    mutation.entity_type,
                    mutation.entity_id,
                    mutation.game_user_id,
                    mutation.role,
                    mutation.join_order,
                    next_version,
                    committed_at,
                ),
            )
            operation = "insert"
        else:
            connection.execute(
                """
                UPDATE shared_member
                SET entity_id = ?, role = ?, join_order = ?, version = ?, updated_at = ?
                WHERE entity_type = ? AND game_user_id = ?
                """,
                (
                    mutation.entity_id,
                    mutation.role,
                    mutation.join_order,
                    next_version,
                    committed_at,
                    mutation.entity_type,
                    mutation.game_user_id,
                ),
            )
            operation = "update"
    except sqlite3.IntegrityError as exc:
        raise SharedConstraintError("共享成员归属或顺序违反唯一约束") from exc
    return MutationChange(
        "shared_member",
        mutation.game_user_id,
        mutation.entity_type,
        mutation.entity_id,
        operation,
        current_version or None,
        next_version,
    )


def _snapshot(
    address: StateAddress, row: sqlite3.Row | tuple[object, ...]
) -> StateSnapshot:
    state_json, version, updated_at = row
    value = json.loads(str(state_json))
    if not isinstance(value, dict):
        raise DatabaseError("状态 JSON 根值必须是对象")
    return StateSnapshot(address, freeze_json(value), int(version), str(updated_at))


def _replayed_receipt(
    game_user_id: str,
    request_id: str,
    row: sqlite3.Row | tuple[object, ...],
    stored: Mapping[str, object],
) -> TransactionReceipt:
    changes = tuple(
        MutationChange(
            str(change.get("scope", "player_state")),
            str(change["game_user_id"]),
            str(change["state_type"]),
            str(change["state_key"]),
            str(change["operation"]),
            _optional_int(change.get("before_version")),
            _optional_int(change.get("after_version")),
        )
        for change in stored.get("changes", [])
    )
    return TransactionReceipt(
        transaction_id=str(row[0]),
        game_user_id=game_user_id,
        request_id=request_id,
        business_type=str(row[1]),
        committed_at=str(row[3]),
        replayed=True,
        changes=changes,
    )


def _validate_command(command: TransactionCommand) -> None:
    for value, label in (
        (command.game_user_id, "game_user_id"),
        (command.request_id, "request_id"),
        (command.business_type, "business_type"),
    ):
        _validate_text(value, label)
    if command.expires_at is not None and command.expires_at.utcoffset() is None:
        raise ValueError("事务确认截止时间必须带时区")
    if not command.operations:
        raise ValueError("事务至少需要一项状态变更")
    addresses = set()
    for operation in command.operations:
        if hasattr(operation, "expected_version") and (
            isinstance(operation.expected_version, bool)
            or operation.expected_version < 0
        ):
            raise ValueError("expected_version 不能小于 0")
        if isinstance(operation, StateMutation):
            _validate_text(operation.game_user_id, "operation.game_user_id")
            _validate_text(operation.state_type, "state_type")
            _validate_text(operation.state_key, "state_key")
            if not isinstance(operation.check_only, bool):
                raise ValueError("状态只读守卫必须是布尔值")
            address = (
                operation.game_user_id,
                operation.state_type,
                operation.state_key,
            )
        elif isinstance(operation, LocationMutation):
            _validate_text(operation.game_user_id, "operation.game_user_id")
            _validate_space(operation.space_type, operation.space_id)
            if not isinstance(operation.check_only, bool):
                raise ValueError("位置只读守卫必须是布尔值")
            address = (operation.game_user_id, "location", "main")
        elif isinstance(operation, SharedEntityMutation):
            _validate_text(operation.entity_type, "entity_type")
            _validate_text(operation.entity_id, "entity_id")
            if not isinstance(operation.check_only, bool):
                raise ValueError("共享实体只读守卫必须是布尔值")
            address = ("shared_entity", operation.entity_type, operation.entity_id)
        elif isinstance(operation, SharedMemberMutation):
            _validate_text(operation.entity_type, "entity_type")
            _validate_text(operation.game_user_id, "operation.game_user_id")
            address = ("shared_member", operation.entity_type, operation.game_user_id)
            if not isinstance(operation.check_only, bool):
                raise ValueError("共享成员只读守卫必须是布尔值")
            if operation.entity_id is not None:
                _validate_text(operation.entity_id, "entity_id")
        else:
            raise ValueError("未知事务操作")
        if address in addresses:
            raise ValueError("同一事务不能重复修改同一状态")
        addresses.add(address)
        if isinstance(operation, StateMutation) and operation.value is not None:
            if not isinstance(operation.value, Mapping):
                raise TypeError("状态 JSON 根值必须是对象")
            _encode(operation.value)
        if isinstance(operation, LocationMutation) and operation.xy is not None:
            _validate_xy(operation.xy)
        if isinstance(operation, SharedEntityMutation) and operation.value is not None:
            if not isinstance(operation.value, Mapping):
                raise TypeError("共享实体 JSON 根值必须是对象")
            _encode(operation.value)
    if not isinstance(command.payload, Mapping):
        raise TypeError("事务 payload 根值必须是对象")
    _encode(command.payload)


def _validate_address(address: StateAddress) -> None:
    _validate_text(address.game_user_id, "game_user_id")
    _validate_text(address.state_type, "state_type")
    _validate_text(address.state_key, "state_key")


def _validate_text(value: object, label: str) -> None:
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError(f"{label } 必须是无首尾空白的非空字符串")


def _validate_space(space_type: object, space_id: object) -> None:
    if error := _space_validation_error(space_type, space_id):
        raise ValueError(error)


def _space_validation_error(space_type: object, space_id: object) -> str | None:
    normalized_type = str(space_type or "").strip()
    normalized_id = str(space_id or "").strip()
    if not normalized_type:
        return "space_type 必须是非空字符串"
    if normalized_type == "地表" and normalized_id:
        return "地表空间不能包含 space_id"
    if normalized_type != "地表" and not normalized_id:
        return "非地表空间必须包含 space_id"
    return None


def _command_json(
    command: TransactionCommand,
    storages: dict[tuple[str, str], Mapping[str, object]] | None = None,
) -> dict[str, object]:
    """事务指纹。`storages` 非空时顺带交出每个共享实体**规范化后的正文**。

    交给调用方是为了**同一份正文只规范化一次**：指纹里要它，真正落库时也要它，
    而规范化一趟要走完整棵树（实测 15 对 15 的战报 58 万字符），走两趟纯属白做。
    """

    return {
        "business_type": command.business_type,
        **({"expires_at": command.expires_at.isoformat()} if command.expires_at is not None else {}),
        "operations": [
            _operation_json(operation, storages) for operation in command.operations
        ],
        "payload": _json_value(command.payload),
    }


def _change_json(change: MutationChange) -> dict[str, object]:
    return {
        "scope": change.scope,
        "game_user_id": change.game_user_id,
        "state_type": change.state_type,
        "state_key": change.state_key,
        "operation": change.operation,
        "before_version": change.before_version,
        "after_version": change.after_version,
    }


def _operation_json(
    operation: (
        StateMutation | LocationMutation | SharedEntityMutation | SharedMemberMutation
    ),
    storages: dict[tuple[str, str], Mapping[str, object]] | None = None,
) -> dict[str, object]:
    if isinstance(operation, StateMutation):
        return {
            "kind": "state",
            "game_user_id": operation.game_user_id,
            "state_type": operation.state_type,
            "state_key": operation.state_key,
            # 只读守卫只保存事实摘要，不把临时正文复制进永久交割回执。
            **({"value_hash": hashlib.sha256(_encode(operation.value).encode("utf-8")).hexdigest()}
               if operation.check_only else {"value": _json_value(operation.value)}),
            "expected_version": operation.expected_version,
            **({"insert_version": operation.insert_version} if operation.insert_version != 1 else {}),
            "check_only": operation.check_only,
        }
    if isinstance(operation, LocationMutation):
        return {
            "kind": "location",
            "game_user_id": operation.game_user_id,
            "xy": list(operation.xy) if operation.xy is not None else None,
            "expected_version": operation.expected_version,
            "space_type": operation.space_type,
            "space_id": operation.space_id,
            "check_only": operation.check_only,
        }
    if isinstance(operation, SharedEntityMutation):
        storage = (
            None
            if operation.value is None
            else _shared_entity_storage(
                operation.entity_type, operation.entity_id, operation.value
            )
        )
        if storage is not None and storages is not None:
            # 同一事务不许重复改同一状态（`_validate_command` 已查死），所以地址做键唯一。
            storages[(operation.entity_type, operation.entity_id)] = storage
        return {
            "kind": "shared_entity",
            "entity_type": operation.entity_type,
            "entity_id": operation.entity_id,
            "entity_name": (
                None
                if operation.value is None
                else str(operation.value.get("名称") or "").strip()
            ),
            "value": storage,
            "expected_version": operation.expected_version,
            "check_only": operation.check_only,
        }
    if isinstance(operation, SharedMemberMutation):
        return {
            "kind": "shared_member",
            "entity_type": operation.entity_type,
            "game_user_id": operation.game_user_id,
            "entity_id": operation.entity_id,
            "role": operation.role,
            "join_order": operation.join_order,
            "expected_version": operation.expected_version,
            "check_only": operation.check_only,
        }
    raise ValueError("未知事务操作")


def _validate_xy(value: object) -> tuple[int, int]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or any(isinstance(item, bool) or not isinstance(item, int) for item in value)
    ):
        raise ValueError("xy 必须是两个整数")
    return int(value[0]), int(value[1])


def _json_value(value: object) -> object:
    if isinstance(value, Mapping):
        result: dict[str, object] = {}
        for key, raw in value.items():
            if not isinstance(key, str) or not key:
                raise ValueError("JSON 对象键必须是非空字符串")
            if key in result:
                raise ValueError(f"JSON 对象存在重复键:{key }")
            result[key] = _json_value(raw)
        return result
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


def _encode(value: object) -> str:
    try:
        return json.dumps(
            _json_value(value),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except TypeError as exc:
        raise ValueError("状态数据必须是可序列化 JSON") from exc


def _encode_ready(value: object) -> str:
    """`_encode` 的「值**已经过** `_json_value`」版本：不再走一遍转换。

    只给「刚刚由 `_json_value` 造出来的对象」用。`_json_value` 是幂等的，所以省掉的
    那一遍只影响耗时，不影响落盘字符串或报错——键非字符串、键重复这些判据在造这份对象时
    已经查过，`json.dumps` 的 `TypeError` 分支照旧。
    """

    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except TypeError as exc:
        raise ValueError("状态数据必须是可序列化 JSON") from exc


def _shared_entity_storage(
    entity_type: str, entity_id: str, value: Mapping[str, object]
) -> dict[str, object]:
    """共享实体只保存可变正文；身份字段由实体列唯一承载。"""

    identity_fields = {"名称"}
    identity_field = _SHARED_ENTITY_ID_FIELDS.get(entity_type)
    if identity_field is not None:
        declared_id = str(value.get(identity_field) or "").strip()
        if declared_id and declared_id != entity_id:
            raise ValueError(f"共享实体{identity_field }必须与实体地址一致")
        identity_fields.add(identity_field)
    return _json_value(
        {key: raw for key, raw in value.items() if key not in identity_fields}
    )


def _shared_entity_view(
    value: Mapping[str, object],
    entity_type: str,
    entity_id: str,
    entity_name: str,
) -> dict[str, object]:
    """读取时补回公共契约需要的身份字段，但不重复落盘。"""

    result = dict(value)
    result["名称"] = entity_name
    identity_field = _SHARED_ENTITY_ID_FIELDS.get(entity_type)
    if identity_field is not None:
        result[identity_field] = entity_id
    return result


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _optional_int(value: object) -> int | None:
    return int(value) if value is not None else None


def _chunks[T](values: tuple[T, ...], size: int) -> Iterator[tuple[T, ...]]:
    for start in range(0, len(values), size):
        yield values[start : start + size]


__all__ = ["SQLiteStateStore"]
