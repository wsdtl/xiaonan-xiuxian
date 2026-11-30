"""辅助路由的事件表：只保留官方 WS 入站审计事件。"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

from .contracts import RouteEvent


class AssistRouterStore:
    def __init__(
        self,
        path: Path,
        *,
        max_events: int = 20000,
        retention_seconds: int = 600,
    ) -> None:
        self.path = Path(path)
        self.max_events = max_events
        self.retention_seconds = retention_seconds
        self._lock = threading.Lock()
        self._connection: sqlite3.Connection | None = None

    def open(self) -> None:
        with self._lock:
            if self._connection is not None:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    official_bot_key TEXT NOT NULL,
                    scene TEXT NOT NULL,
                    delivery_target_id TEXT NOT NULL,
                    platform_user_id TEXT NOT NULL DEFAULT '',
                    qq_uin TEXT NOT NULL DEFAULT '',
                    sender_nickname TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    occurred_at REAL NOT NULL,
                    text TEXT NOT NULL,
                    user_consumed INTEGER NOT NULL DEFAULT 0,
                    group_consumed INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS events_message_unique
                    ON events(source, official_bot_key, message_id)
                    WHERE message_id <> '';
                """
            )
            self._connection = connection

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                self._connection.close()
                self._connection = None

    def _require(self) -> sqlite3.Connection:
        if self._connection is None:
            raise RuntimeError("AssistRouterStore 未打开")
        return self._connection

    def insert_event(self, event: RouteEvent) -> int:
        now = time.time()
        with self._lock:
            connection = self._require()
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO events
                (source, official_bot_key, scene, delivery_target_id,
                 platform_user_id, qq_uin, sender_nickname,
                 message_id, occurred_at, text, user_consumed, group_consumed,
                 created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)
                """,
                (
                    event.source,
                    event.official_bot_key,
                    event.scene,
                    event.delivery_target_id,
                    event.platform_user_id,
                    event.qq_uin,
                    event.sender_nickname,
                    event.message_id,
                    event.occurred_at,
                    event.text,
                    now,
                ),
            )
            if cursor.rowcount == 0 and event.message_id:
                row = connection.execute(
                    "SELECT id FROM events WHERE source = ? AND official_bot_key = ? AND message_id = ?",
                    (event.source, event.official_bot_key, event.message_id),
                ).fetchone()
                connection.commit()
                if row is not None:
                    return int(row["id"])
            connection.commit()
            self._prune(connection, now)
            return int(cursor.lastrowid)

    def _prune(self, connection: sqlite3.Connection, now: float) -> None:
        connection.execute(
            "DELETE FROM events WHERE occurred_at < ?",
            (now - self.retention_seconds,),
        )
        connection.execute(
            "DELETE FROM events WHERE id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT ?)",
            (self.max_events,),
        )
        connection.commit()
