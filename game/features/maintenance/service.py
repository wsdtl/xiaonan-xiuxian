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
    StateConflictError,
    TransactionCommand,
)
from game.core.transaction_log import TransactionLogService

#: 活动键总量超过它才裁旧记录；低于阈值时保留现状，避免每次巡检都写库。
ACTIVITY_KEY_THRESHOLD = 200
#: 战报/消息流水的行数上限；与写入路径的常量保持一致。
BATTLE_MAX_ROWS = 2_000
MESSAGE_MAX_ROWS = 1_000

ACTIVITY_TYPES = (
    "gathering_session",
    "gathering_settlement",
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
        """定时巡检：展示流水 TTL、战报/消息行数、活动记录阈值。"""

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
        protected_ids: set[str] = set()
        guards = []
        reference_fields = {"采集编号", "闭关编号", "探险编号"}
        def protect(value):
            if isinstance(value, Mapping):
                for key, child in value.items():
                    if key in reference_fields and isinstance(child, str):
                        protected_ids.add(child)
                    else:
                        protect(child)
            elif isinstance(value, (tuple, list)):
                for child in value:
                    protect(child)
        pointer_addresses = (("retreat_latest", "main"), ("exploration_latest", "main"),
                             ("gathering_latest", "采药"), ("gathering_latest", "采矿"),
                             ("player_state", "main"))
        for game_user_id, values in snapshots.items():
            by_key = {(v.address.state_type, v.address.state_key): v for v in values}
            for kind, key in pointer_addresses:
                record = by_key.get((kind, key))
                if record is not None:
                    protect(record.value)
                guards.append(StateMutation(game_user_id, kind, key,
                    record.value if record else None, record.version if record else 0, check_only=True))
            for payload in await self._database.committed_payloads(game_user_id):
                protect(payload)
        deletes = []
        for values in snapshots.values():
            for value in values:
                kind, key = value.address.state_type, value.address.state_key
                if kind not in ACTIVITY_TYPES:
                    continue
                session_id = key.split(":", 1)[0] if kind == "exploration_battle" else key
                if session_id not in protected_ids:
                    deletes.append(StateMutation(value.address.game_user_id, kind, key,
                                                 None, value.version))
        if not deletes:
            return 0
        try:
            await self._database.commit(TransactionCommand(
                "maintenance", f"历史数据清理:{datetime.now(timezone.utc).isoformat()}",
                "历史数据清理", tuple(guards + deletes), {"删除": len(deletes)}))
        except StateConflictError:
            # 任何指针或活动状态竞争都推迟至下次巡检，不追着在线活动重试。
            return 0
        return len(deletes)



__all__ = ["ACTIVITY_KEY_THRESHOLD", "MaintenanceFeature", "MaintenanceReport"]
