"""展示事务流水的落库与保留策略；不承担防重复判定。"""

from __future__ import annotations

import pathlib
import sqlite3
import time
from dataclasses import dataclass

RECEIPT_TTL_SECONDS = 7 * 24 * 3600
"""展示流水保留7天；请求事实由存档库独立保留最近 66 条、24 小时。"""


def log_db_path() -> pathlib.Path:
    """事务流水与消息流水、战报同库（路径的单一来源在 battle_report）。"""

    from plugins.xiuxian.game.core.database import runtime_log_database_path

    return pathlib.Path(runtime_log_database_path())


def log_connection(*, initialize: bool = False) -> sqlite3.Connection:
    connection = sqlite3.connect(log_db_path())
    if not initialize:
        return connection
    connection.execute("""
        CREATE TABLE IF NOT EXISTS log_committed_transactions (
            transaction_id TEXT PRIMARY KEY,
            game_user_id        TEXT NOT NULL,
            request_id     TEXT NOT NULL,
            business_type  TEXT NOT NULL,
            changes_json   TEXT NOT NULL,
            committed_at   TEXT NOT NULL,
            expires_at     REAL NOT NULL,
            scope          TEXT NOT NULL DEFAULT ''
        )
        """)
    columns = {
        row[1]
        for row in connection.execute("PRAGMA table_info(log_committed_transactions)")
    }
    if "user_id" in columns and "game_user_id" not in columns:
        connection.execute(
            "ALTER TABLE log_committed_transactions "
            "RENAME COLUMN user_id TO game_user_id"
        )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS ix_log_committed_user_request "
        "ON log_committed_transactions(scope, game_user_id, request_id)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS ix_log_committed_expiry "
        "ON log_committed_transactions(expires_at)"
    )
    return connection


def write_record_on(
    connection,
    scope,
    transaction_id,
    game_user_id,
    request_id,
    business_type,
    changes_json,
    committed_at,
) -> None:
    connection.execute(
        "INSERT OR REPLACE INTO log_committed_transactions "
        "(transaction_id, game_user_id, request_id, business_type, changes_json, committed_at, expires_at, scope) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            transaction_id,
            game_user_id,
            request_id,
            business_type,
            changes_json,
            committed_at,
            time.time() + RECEIPT_TTL_SECONDS,
            scope,
        ),
    )


@dataclass(frozen=True)
class TransactionLogStatus:
    """事务流水微服务的启动状态。"""

    database: str
    table: str


class TransactionLogService:
    """事务流水微服务本体：组合根登记它；SQL 原语仍由本模块的函数提供。

    存档事务完成后追加展示流水；流水故障不影响资产与请求事实。
    """

    def __init__(self) -> None:
        self._status: TransactionLogStatus | None = None

    def initialize(self) -> TransactionLogStatus:
        if self._status is not None:
            raise RuntimeError("事务流水微服务已经初始化")
        connection = log_connection(initialize=True)
        try:
            connection.commit()
        finally:
            connection.close()
        self._status = TransactionLogStatus(
            str(log_db_path()), "log_committed_transactions"
        )
        return self._status

    def status(self) -> TransactionLogStatus:
        if self._status is None:
            raise RuntimeError("事务流水微服务尚未初始化")
        return self._status

    def prune_expired(self, *, now: float | None = None, batch_size: int = 5000) -> int:
        return prune_expired(now=now, batch_size=batch_size)


def write_record(
    scope,
    transaction_id,
    game_user_id,
    request_id,
    business_type,
    changes_json,
    committed_at,
) -> None:
    connection = log_connection()
    try:
        write_record_on(
            connection,
            scope,
            transaction_id,
            game_user_id,
            request_id,
            business_type,
            changes_json,
            committed_at,
        )
        connection.commit()
    finally:
        connection.close()


def prune_expired(*, now: float | None = None, batch_size: int = 5000) -> int:
    """全库删过期展示流水，按批提交；返回删掉的条数。

    这里不按 scope 过滤，任何来源的过期行都删；有效行（expires_at > now）不动。
    """

    timestamp = time.time() if now is None else float(now)
    if batch_size < 1:
        raise ValueError("batch_size 必须是正整数")
    connection = log_connection()
    removed = 0
    try:
        # SQLite 的 DELETE ... LIMIT 受编译选项影响，用 rowid 子查询最稳。
        while True:
            cursor = connection.execute(
                "DELETE FROM log_committed_transactions "
                "WHERE rowid IN ("
                " SELECT rowid FROM log_committed_transactions"
                " WHERE expires_at <= ? LIMIT ?"
                ")",
                (timestamp, batch_size),
            )
            connection.commit()
            done = int(cursor.rowcount or 0)
            removed += done
            if done < batch_size:
                break
    finally:
        connection.close()
    return removed


__all__ = [
    "RECEIPT_TTL_SECONDS", "TransactionLogService", "TransactionLogStatus",
    "log_connection", "log_db_path", "prune_expired", "write_record",
]
