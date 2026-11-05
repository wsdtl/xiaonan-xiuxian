"""历史日志与活动记录的自动保留。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

from game.core.database import (
    BattleReportStore,
    DatabaseService,
    MessageFlowStore,
    StateMutation,
    TransactionCommand,
)
from game.core.transaction_log import TransactionLogService

#: 活动键总量超过它才裁旧记录；低于阈值时保留现状，避免每次巡检都写库。
ACTIVITY_KEY_THRESHOLD = 200
#: 战报/消息流水的行数上限；与写入路径的常量保持一致。
BATTLE_MAX_ROWS = 2_000
MESSAGE_MAX_ROWS = 1_000

ACTIVITY_TYPES = (
    "retreat_session",
    "retreat_settlement",
    "exploration_session",
    "exploration_settlement",
    "exploration_battle",
)
LATEST_POINTERS = (
    ("retreat_latest", "retreat", "闭关编号"),
    ("exploration_latest", "exploration", "探险编号"),
)


@dataclass(frozen=True)
class MaintenanceReport:
    """一次巡检删了多少；0 表示低于阈值或没有过期。"""

    receipts: int = 0
    battles: int = 0
    messages: int = 0
    activity_keys: int = 0


class MaintenanceFeature:
    """只做保留阈值内的删除，不参与玩法结算。"""

    def __init__(
        self,
        database: DatabaseService,
        transaction_log: TransactionLogService,
        battle_reports: BattleReportStore,
        message_flows: MessageFlowStore,
    ) -> None:
        self._database = database
        self._transaction_log = transaction_log
        self._battle_reports = battle_reports
        self._message_flows = message_flows
        self._initialized = False

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("维护微服务已经初始化")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于维护微服务启动")
        self._initialized = True

    async def run_due(self) -> MaintenanceReport:
        """定时巡检：回执 TTL、战报/消息行数、活动记录阈值。"""

        if not self._initialized:
            raise RuntimeError("维护微服务尚未初始化")
        receipts = await asyncio.to_thread(self._transaction_log.prune_expired)
        now = time.time()
        await asyncio.to_thread(
            self._battle_reports.cleanup,
            now_timestamp=now,
            max_rows=BATTLE_MAX_ROWS,
        )
        await asyncio.to_thread(
            self._message_flows.cleanup,
            now_timestamp=now,
            max_rows=MESSAGE_MAX_ROWS,
        )
        activity = await self._prune_activity()
        return MaintenanceReport(receipts=receipts, activity_keys=activity)

    async def _prune_activity(self) -> int:
        owners = [
            str(uid)
            for uid, _value in await self._database.list_state_values(
                "character", "main"
            )
        ]
        snapshots: dict[str, tuple] = {}
        total = 0
        for game_user_id in owners:
            values = await self._database.list_for_user(game_user_id)
            snapshots[game_user_id] = values
            total += sum(
                1 for value in values if value.address.state_type in ACTIVITY_TYPES
            )
        if total <= ACTIVITY_KEY_THRESHOLD:
            return 0
        keep_sessions: set[tuple[str, str, str]] = set()
        keep_battles: set[tuple[str, str]] = set()
        for game_user_id, values in snapshots.items():
            for value in values:
                for latest_type, kind, id_field in LATEST_POINTERS:
                    if (
                        value.address.state_type != latest_type
                        or value.address.state_key != "main"
                    ):
                        continue
                    payload = value.value if isinstance(value.value, Mapping) else {}
                    owner = str(payload.get("发起者") or "")
                    session_id = str(payload.get(id_field) or "")
                    if not owner or not session_id:
                        continue
                    keep_sessions.add((owner, f"{kind }_session", session_id))
                    keep_sessions.add((owner, f"{kind }_settlement", session_id))
                    if kind == "exploration":
                        keep_battles.add((owner, session_id))
        removed = 0
        for game_user_id, values in snapshots.items():
            deletes = []
            for value in values:
                state_type = value.address.state_type
                state_key = value.address.state_key
                if state_type in (
                    "retreat_session",
                    "retreat_settlement",
                    "exploration_session",
                    "exploration_settlement",
                ):
                    if (game_user_id, state_type, state_key) not in keep_sessions:
                        deletes.append(value)
                elif state_type == "exploration_battle":
                    session_id = state_key.split(":", 1)[0]
                    if (game_user_id, session_id) not in keep_battles:
                        deletes.append(value)
            if not deletes:
                continue
            request_id = f"历史数据清理:{datetime .now (timezone .utc ).isoformat ()}:{game_user_id }"
            operations = tuple(
                StateMutation(
                    game_user_id,
                    value.address.state_type,
                    value.address.state_key,
                    None,
                    value.version,
                )
                for value in deletes
            )
            await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    "历史数据清理",
                    operations,
                    {"删除": len(operations)},
                )
            )
            removed += len(deletes)
        return removed


__all__ = ["ACTIVITY_KEY_THRESHOLD", "MaintenanceFeature", "MaintenanceReport"]
