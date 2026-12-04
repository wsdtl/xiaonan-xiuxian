"""历史日志与活动记录的自动保留。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone

from plugins.xiuxian.game.core.activity_shared import ActivityRetention
from plugins.xiuxian.game.core.data import JsonDataService, positive_int
from plugins.xiuxian.game.core.database import (
    BattleReportStore,
    DatabaseService,
    StateMutation,
    StateConflictError,
    StateSnapshot,
    TransactionCommand,
)
from plugins.xiuxian.game.core.player_state import STATE_KEY, STATE_TYPE
from plugins.xiuxian.game.core.transaction_log import RECEIPT_TTL_SECONDS, TransactionLogService
from ...core.service_base import InitializedService

@dataclass(frozen=True)
class MaintenanceReport:
    """一次巡检删了多少；0 表示低于阈值或没有过期。"""

    receipts: int = 0
    activity_keys: int = 0
    temporary_records: int = 0


class MaintenanceFeature(InitializedService):
    """只做保留阈值内的删除，不参与玩法结算。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        transaction_log: TransactionLogService,
        battle_reports: BattleReportStore,
        activities: tuple[ActivityRetention, ...],
    ) -> None:
        super().__init__(
            "维护微服务尚未初始化",
            "维护微服务已经初始化",
        )
        self._data = data
        self._database = database
        self._transaction_log = transaction_log
        self._battle_reports = battle_reports
        self._activities = activities
        self._activity_key_threshold = 0

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于维护微服务启动")
        rules = self._data.dataset("维护规则").get("维护")
        if not isinstance(rules, Mapping):
            raise RuntimeError("基础/定义/维护.json 缺少维护数据")
        self._activity_key_threshold = positive_int(rules.get("活动键阈值"), "维护.活动键阈值")
        self._initialized = True

    async def run_due(self) -> MaintenanceReport:
        """定时巡检：展示流水 TTL、战报行数、活动记录阈值。"""

        if not self._initialized:
            raise RuntimeError("维护微服务尚未初始化")
        receipts = await asyncio.to_thread(self._transaction_log.prune_expired)
        now = time.time()
        await asyncio.to_thread(
            self._battle_reports.cleanup,
            now_timestamp=now,
        )
        temporary = await self._database.prune_temporary(
            before=datetime.fromtimestamp(now - RECEIPT_TTL_SECONDS, timezone.utc))
        activity = await self._prune_activity()
        return MaintenanceReport(receipts=receipts, activity_keys=activity, temporary_records=temporary)

    async def _prune_activity(self) -> int:
        owners = {
            record_type: activity
            for activity in self._activities
            for record_type in activity.record_types
        }
        pointer_addresses = tuple(
            address for activity in self._activities for address in activity.latest_keys
        ) + ((STATE_TYPE, STATE_KEY),)
        state_types = tuple(dict.fromkeys((*owners, *(kind for kind, _ in pointer_addresses))))
        values = await self._database.scan_state_types(state_types)
        snapshots: dict[str, list[StateSnapshot]] = {}
        for value in values:
            snapshots.setdefault(value.address.game_user_id, []).append(value)
        total = sum(value.address.state_type in owners for value in values)
        if total <= self._activity_key_threshold:
            return 0
        protected_ids: set[str] = set()
        guards = []
        reference_fields = {activity.reference_field for activity in self._activities}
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
        for game_user_id, values in snapshots.items():
            by_key = {(v.address.state_type, v.address.state_key): v for v in values}
            for kind, key in pointer_addresses:
                record = by_key.get((kind, key))
                if record is not None:
                    protect(record.value)
                guards.append(StateMutation(game_user_id, kind, key,
                    record.value if record else None, record.version if record else 0, check_only=True))
        async for payload in self._database.iter_committed_payloads():
            protect(payload)
        deletes = []
        for values in snapshots.values():
            for value in values:
                kind, key = value.address.state_type, value.address.state_key
                owner = owners.get(kind)
                if owner is None:
                    continue
                session_id = owner.session_id(kind, key)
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



__all__ = ["MaintenanceFeature", "MaintenanceReport"]
