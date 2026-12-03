"""运行期非资产记录：短期战报仓储。

战报是**非资产数据**：不归任何玩家拥有，只按编号对外分享，只留一段时间；
因此与事务流水、消息流水同住在非资产库（database/runtime_log.db），共用 expires_at 与定时清理。

**为什么在 core/database**：切磋与宗门战两个核心产出战报，需要同一个
`BattleReportSink` 实现；战报又是非资产日志，不属于任何玩法状态。
所以仓储归核心数据库基础设施，`zhanbao` 玩法只保留展示与页面读取。"""

from __future__ import annotations

import base64
import binascii
import sqlite3
import time
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from .battle_report import (
    BattleReportSink,
)
from .storage import RetentionTableStore

#: 战报本体的打包前缀：存进去前 zlib 最高级别压缩，读出来再解。战报比消息重得多，不压会撑爆库。
_PACK_PREFIX = "gz:"


def _pack(text: str) -> str:
    """战报本体统一以 zlib 9 级压缩存储。"""

    return _PACK_PREFIX + base64.b64encode(
        zlib.compress(text.encode("utf-8"), 9)
    ).decode("ascii")


def _unpack(text: str) -> str:
    """只读取当前压缩格式。"""

    if not text.startswith(_PACK_PREFIX):
        raise ValueError("战报载荷必须使用当前压缩格式")
    try:
        compressed = base64.b64decode(text[len(_PACK_PREFIX):], validate=True)
        return zlib.decompress(compressed).decode("utf-8")
    except (binascii.Error, zlib.error, UnicodeError) as exc:
        raise ValueError("战报压缩内容无法读取") from exc


#: 战报类型：只有这几种会被登记，别的取值一律拒绝。
KINDS = ("切磋", "宗门战", "探险", "周本")


@dataclass(frozen=True)
class BattleReportRow:
    """持久化层返回的原始战报行。"""

    report_id: str
    kind: str
    participants: str
    finished_at: str
    finished_timestamp: float
    report_json: str
    expires_at: float


@dataclass(frozen=True)
class BattleReportSummary:
    report_id: str
    kind: str
    participants: str
    finished_at: str
    finished_timestamp: float


class BattleReportExpiredError(ValueError):
    """战报仍有记录，但已经过期。"""


class BattleReportStore(RetentionTableStore):
    """只负责非资产战报表的写入、按编号读取与过期清理，不解释战报内容。"""

    def __init__(
        self,
        path: Path | str,
        *,
        retention_seconds: int,
        max_rows: int,
        busy_timeout_ms: int = 5000,
    ) -> None:
        super().__init__(
            path, retention_seconds=retention_seconds, busy_timeout_ms=busy_timeout_ms,
        )
        self.max_rows = max(1, int(max_rows))

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS log_battle_reports (
                    report_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    participants TEXT NOT NULL,
                    finished_at TEXT NOT NULL,
                    finished_timestamp REAL NOT NULL,
                    report_json TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_log_battle_reports_expires
                ON log_battle_reports(expires_at);
                CREATE INDEX IF NOT EXISTS ix_log_battle_reports_finished
                ON log_battle_reports(finished_timestamp);
                """
            )

    def save(
        self,
        *,
        report_id: str,
        kind: str,
        participants: Sequence[str],
        finished_at: str,
        finished_timestamp: float,
        report_json: str,
    ) -> BattleReportRow:
        """按编号登记一份战报；同一编号重复登记以最后一次为准。"""

        identifier = str(report_id or "").strip()
        if not identifier:
            raise ValueError("战报编号必须是非空文本")
        if kind not in KINDS:
            raise ValueError(f"战报类型只能是:{','.join(KINDS)}")
        if not str(report_json or "").strip():
            raise ValueError("战报本体不能为空")
        names = tuple(str(name) for name in participants)
        expires_at = float(finished_timestamp) + self.retention_seconds
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO log_battle_reports (
                    report_id, kind, participants, finished_at,
                    finished_timestamp, report_json, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(report_id) DO UPDATE SET
                    kind = excluded.kind,
                    participants = excluded.participants,
                    finished_at = excluded.finished_at,
                    finished_timestamp = excluded.finished_timestamp,
                    report_json = excluded.report_json,
                    expires_at = excluded.expires_at
                """,
                (
                    identifier,
                    kind,
                    "\n".join(names),
                    str(finished_at),
                    float(finished_timestamp),
                    _pack(str(report_json)),
                    expires_at,
                ),
            )
        # 战报存储按自身的有效期与条数策略回收记录。
        # 顺手做：删掉过期的，再按条数上限裁掉最旧的——不依赖谁来起定时。
        self.cleanup(now_timestamp=time.time())
        return BattleReportRow(identifier, kind, "\n".join(names), str(finished_at),
                               float(finished_timestamp), str(report_json), expires_at)

    def discard_weekly_attempt(self, report_id: str) -> None:
        """回收周本事务失败前预写的战报。"""
        with self._lock, self._connect() as connection:
            connection.execute(
                "DELETE FROM log_battle_reports WHERE report_id = ? AND kind = ?",
                (report_id, "周本"),
            )

    def load(self, report_id: str) -> BattleReportRow | None:
        """按编号取一份**尚未过期**的战报；过期或不存在的都回 None。"""

        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM log_battle_reports WHERE report_id = ? AND expires_at > ?",
                (str(report_id or "").strip(), time.time()),
            ).fetchone()
        return _row(row) if row is not None else None

    def read_detail(self, report_id: str) -> BattleReportRow | None:
        """按同一次读取区分缺失、过期和可读取正文。"""

        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM log_battle_reports WHERE report_id = ?",
                (str(report_id or "").strip(),),
            ).fetchone()
        if row is None:
            return None
        if row["expires_at"] <= time.time():
            raise BattleReportExpiredError("战报已过期")
        return _row(row)

    def active_summaries(self, participant: str) -> list[BattleReportSummary]:
        """按参与者读取未过期的列表字段，保留全部可分栏记录。"""

        separator = chr(10)
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                """
                SELECT report_id, kind, participants, finished_at, finished_timestamp
                FROM log_battle_reports
                WHERE expires_at > ?
                  AND instr(? || participants || ?, ? || ? || ?) > 0
                ORDER BY finished_timestamp DESC, report_id ASC
                """,
                (time.time(), separator, separator, separator, participant, separator),
            ).fetchall()
        return [BattleReportSummary(*row) for row in rows]

    def cleanup(self, *, now_timestamp: float, max_rows: int | None = None) -> None:
        limit = self.max_rows if max_rows is None else max(1, int(max_rows))
        with self._lock, self._connect() as connection:
            connection.execute(
                "DELETE FROM log_battle_reports WHERE expires_at <= ?",
                (float(now_timestamp),),
            )
            connection.execute(
                """
                DELETE FROM log_battle_reports
                WHERE report_id IN (
                    SELECT report_id FROM log_battle_reports
                    ORDER BY finished_timestamp DESC LIMIT -1 OFFSET ?
                )
                """,
                (limit,),
            )
            connection.execute("PRAGMA optimize")
            if int(connection.execute("PRAGMA auto_vacuum").fetchone()[0]) == 2:
                connection.execute("PRAGMA incremental_vacuum(128)")


def _row(row: sqlite3.Row | tuple[object, ...]) -> BattleReportRow:
    return BattleReportRow(
        report_id=str(row["report_id"]),
        kind=str(row["kind"]),
        participants=str(row["participants"]),
        finished_at=str(row["finished_at"]),
        finished_timestamp=float(row["finished_timestamp"]),
        report_json=_unpack(str(row["report_json"])),
        expires_at=float(row["expires_at"]),
    )


__all__ = [
    "BattleReportExpiredError",
    "BattleReportRow",
    "BattleReportSink",
    "BattleReportStore",
    "KINDS",
]
