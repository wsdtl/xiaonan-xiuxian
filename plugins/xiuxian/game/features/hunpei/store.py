"""求子短期请求仓储；正文与认领只使用临时状态表，不建永久副本。

创建由领域编排进统一事务，仓储负责构造请求、查询、认领及过期清理。
"""
from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import RLock
from uuid import uuid4

from plugins.xiuxian.game.core.database import StateMutation

PENDING = "pending"
PROCESSING = "processing"
DONE = "done"
REFUSED = "refused"
REQUEST_STATE = "birth_request"
PENDING_STATE = "birth_pending"


@dataclass(frozen=True)
class BirthRequestRow:
    request_id: str
    asker_id: str
    asker_name: str
    target_game_user_id: str
    target_name: str
    created_at: str
    created_at_timestamp: float
    expires_at: float
    status: str
    result_code: str


class BirthRequestStore:
    def __init__(self, path: Path | str, *, busy_timeout_ms: int = 5000) -> None:
        self.path = Path(path)
        self.busy_timeout_ms = max(1, int(busy_timeout_ms))
        self._lock = RLock()

    def initialize(self) -> None:
        # 临时状态表由数据库核心初始化；本领域只声明自己的查询索引。
        with self._connect() as connection:
            connection.execute("SELECT 1 FROM log_temporary_state LIMIT 1")
            connection.execute("CREATE INDEX IF NOT EXISTS ix_birth_asker ON log_temporary_state "
                               "(state_type, json_extract(value_json, '$.asker_id'))")
            connection.execute("CREATE INDEX IF NOT EXISTS ix_birth_target ON log_temporary_state "
                               "(state_type, json_extract(value_json, '$.target_game_user_id'))")

    def prepare(self, *, request_id: str, asker_id: str, asker_name: str,
                target_game_user_id: str, target_name: str, seconds: int,
                now: float | None = None) -> tuple[BirthRequestRow, StateMutation]:
        """只构造待写请求；准入、发出指针与计日由调用方同事务提交。"""
        identifier = str(request_id or "").strip()
        if not identifier:
            raise ValueError("求子请求编号必须是非空文本")
        stamp = float(time.time() if now is None else now)
        row = BirthRequestRow(identifier, asker_id, asker_name, target_game_user_id,
            target_name, time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(stamp)),
            stamp, stamp + max(1, int(seconds)), PENDING, "")
        value = {**asdict(row), "claim_token": "", "claim_until": 0}
        return row, StateMutation(identifier, REQUEST_STATE, "main", value, 0)

    def find(self, request_id: str) -> BirthRequestRow | None:
        with self._connect() as connection:
            stored = self._stored(connection, str(request_id or "").strip())
        return _convert(stored[0]) if stored is not None else None

    def _rows_for(self, field: str, user: str) -> list[dict]:
        if field not in {"asker_id", "target_game_user_id"}:
            raise ValueError("未知求子查询字段")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT value_json FROM log_temporary_state WHERE state_type = ? "
                f"AND json_extract(value_json, '$.{field}') = ?", (REQUEST_STATE, user),
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def open_for(self, target_game_user_id: str, *, now: float | None = None) -> list[BirthRequestRow]:
        stamp = time.time() if now is None else now
        values = [value for value in self._rows_for("target_game_user_id", target_game_user_id)
                  if value["expires_at"] > stamp and
                  (value["status"] == PENDING or
                   (value["status"] == PROCESSING and value["claim_until"] <= stamp))]
        return [_convert(value) for value in sorted(values, key=lambda value: value["created_at_timestamp"], reverse=True)]

    def latest_open_for(self, target_game_user_id: str, *, now: float | None = None) -> BirthRequestRow | None:
        values = self.open_for(target_game_user_id, now=now)
        return values[0] if values else None

    def open_from(self, asker_id: str, *, now: float | None = None) -> BirthRequestRow | None:
        stamp = time.time() if now is None else now
        values = [value for value in self._rows_for("asker_id", asker_id)
                  if value["expires_at"] > stamp and value["status"] in {PENDING, PROCESSING}]
        return _convert(max(values, key=lambda value: value["created_at_timestamp"])) if values else None

    def _change(self, request_id, accept, update) -> bool:
        with self._lock, self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            stored = self._stored(connection, request_id)
            if stored is None or not accept(stored[0]):
                return False
            value, version = stored
            update(value)
            connection.execute(
                "UPDATE log_temporary_state SET value_json = ?, version = ?, updated_at = ? "
                "WHERE game_user_id = ? AND state_type = ? AND state_key = 'main'",
                (json.dumps(value, ensure_ascii=False), version + 1,
                 time.strftime("%Y-%m-%dT%H:%M:%S%z"), request_id, REQUEST_STATE),
            )
            return True

    def mark(self, request_id: str, status: str, *, result_code: str = "") -> bool:
        if status not in {DONE, REFUSED}:
            raise ValueError("求子请求只能标记为 done 或 refused")
        return self._change(request_id,
            lambda value: value["status"] == PENDING and value["expires_at"] > time.time(),
            lambda value: value.update(status=status, result_code=result_code))

    def claim(self, request_id: str, *, now: float | None = None) -> str | None:
        stamp = time.time() if now is None else now
        token = uuid4().hex
        changed = self._change(request_id,
            lambda value: value["expires_at"] > stamp and (value["status"] == PENDING or
                          (value["status"] == PROCESSING and value["claim_until"] <= stamp)),
            lambda value: value.update(status=PROCESSING, claim_token=token, claim_until=stamp + 30))
        return token if changed else None

    def claim_guard(self, request_id: str, token: str) -> StateMutation:
        with self._connect() as connection:
            stored = self._stored(connection, request_id)
        if stored is None:
            raise ValueError("求子执行认领已经失效,请重试")
        value, version = stored
        if value["status"] != PROCESSING or value["claim_token"] != token or value["claim_until"] <= time.time():
            raise ValueError("求子执行认领已经失效,请重试")
        return StateMutation(request_id, REQUEST_STATE, "main", value, version, check_only=True)

    def release(self, request_id: str, token: str) -> None:
        self._change(request_id,
            lambda value: value["status"] == PROCESSING and value["claim_token"] == token,
            lambda value: value.update(status=PENDING, claim_token="", claim_until=0))

    def finish(self, request_id: str, result_code: str) -> None:
        self._change(request_id, lambda value: value["status"] in {PENDING, PROCESSING},
            lambda value: value.update(status=DONE, result_code=result_code, claim_token="", claim_until=0))

    def cleanup(self, *, now: float | None = None) -> int:
        stamp = time.time() if now is None else now
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM log_temporary_state WHERE state_type = ? "
                "AND json_extract(value_json, '$.expires_at') <= ?", (REQUEST_STATE, stamp))
            return cursor.rowcount

    def _stored(self, connection, request_id):
        row = connection.execute(
            "SELECT value_json, version FROM log_temporary_state WHERE game_user_id = ? "
            "AND state_type = ? AND state_key = 'main'", (request_id, REQUEST_STATE),
        ).fetchone()
        return (json.loads(row[0]), row[1]) if row is not None else None

    def _connect(self):
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA busy_timeout = %d" % self.busy_timeout_ms)
        return _Closing(connection)


class _Closing:
    def __init__(self, connection):
        self._connection = connection

    def __enter__(self):
        return self._connection

    def __exit__(self, exc_type, exc, traceback):
        try:
            if exc_type is None:
                self._connection.commit()
        finally:
            self._connection.close()


def _convert(value):
    return BirthRequestRow(**{field: value[field] for field in BirthRequestRow.__dataclass_fields__})


__all__ = ["DONE", "PENDING", "PROCESSING", "REFUSED", "REQUEST_STATE",
           "PENDING_STATE", "BirthRequestRow", "BirthRequestStore"]
