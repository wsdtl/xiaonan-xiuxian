"""异步核心数据库微服务门面。

双份设定：本注释 + 文档/架构/数据库核心.md。
本服务不解释角色、物品、战斗或世界 JSON。
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from pathlib import Path

from .contracts import (
    CommittedTransaction,
    DatabaseMutation,
    DatabaseStatus,
    LocationRecord,
    NearbyLocationRecord,
    SharedEntityRecord,
    SharedMemberRecord,
    StateAddress,
    StateMutation,
    StateSnapshot,
    TransactionCommand,
    TransactionReceipt,
)
from .storage import SQLiteStateStore

#: 盖「修行日」的对象：人物主状态。写在数据库提交这一层，是因为全库只有这一个是玩家动作的公共出口
#: ——命令派发器在 `launch/`（不许动），也没有每日/签到钩子。系统定时任务写的是别的状态，不会误盖。
TRAINING_TARGET = ("character", "main")


def _stamp_training_day(command: TransactionCommand) -> TransactionCommand:
    """给写人物主状态的事务盖一个「今天修行过」的日戳。

    年龄按**修行日数**走，不按现实天数：离开多久都只算回来的那一天，所以久未回归不会把年龄顶到寿元上限。
    一天只盖一次（同一天重复写状态不会重复计数）。
    """

    from dataclasses import replace
    from datetime import date

    today = date.today().isoformat()
    operations: list[DatabaseMutation] = []
    stamped = False
    for operation in command.operations:
        if (
            isinstance(operation, StateMutation)
            and not operation.check_only
            and (operation.state_type, operation.state_key) == TRAINING_TARGET
            and isinstance(operation.value, Mapping)
        ):
            value = dict(operation.value)
            if value.get("最近修行日") != today:
                value["最近修行日"] = today
                value["修行日数"] = int(value.get("修行日数") or 0) + 1
                operation = replace(operation, value=value)
                stamped = True
        operations.append(operation)
    if not stamped:
        return command
    return replace(command, operations=tuple(operations))


def replay_after_race(command_parameter: str | None = None, *, user_parameter: str = "game_user_id"):
    """并发另一执行已提交时，重入原入口一次，由入口核验意图并还原原结果。

    不重跑未提交的失败，不自行猜测领域参数，不递归重试。
    """
    from functools import wraps
    from inspect import signature
    def decorate(method):
        parameters = signature(method)
        @wraps(method)
        async def run(self, *args, **kwargs):
            try:
                return await method(self, *args, **kwargs)
            except Exception:
                values = parameters.bind(self, *args, **kwargs).arguments
                if command_parameter is not None:
                    command = values[command_parameter]
                    user = getattr(command, "game_user_id", None) or getattr(command, "owner_user_id", None)
                    request = command.request_id
                else:
                    user, request = values[user_parameter], values["request_id"]
                if await self._database.committed_transaction(user, request) is None:
                    raise
                return await method(self, *args, **kwargs)
        return run
    return decorate


class DatabaseService:
    """为所有玩法提供异步状态读取和原子事务提交。"""

    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 5000) -> None:
        self._store = SQLiteStateStore(path, busy_timeout_ms=busy_timeout_ms)
        self._initialized = False

    @property
    def path(self) -> Path:
        return self._store.path

    def initialize(self) -> DatabaseStatus:
        """启动时建表；服务运行期间不改变结构。"""

        if self._initialized:
            raise RuntimeError("核心数据库已经初始化")
        self._store.initialize()
        self._initialized = True
        return self.status()

    def status(self) -> DatabaseStatus:
        (
            state_count,
            location_count,
            transaction_count,
            shared_entity_count,
            shared_member_count,
        ) = (
            self._store.counts() if self._initialized else (0, 0, 0, 0, 0, 0)
        )
        return DatabaseStatus(
            initialized=self._initialized,
            path=self.path,
            state_count=state_count,
            location_count=location_count,
            transaction_count=transaction_count,
            shared_entity_count=shared_entity_count,
            shared_member_count=shared_member_count,
        )

    async def get(self, address: StateAddress) -> StateSnapshot | None:
        self._require_initialized()
        return await asyncio.to_thread(self._store.get, address)

    async def list_for_user(
        self, game_user_id: str, *, state_type: str | None = None
    ) -> tuple[StateSnapshot, ...]:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.list_for_user, game_user_id, state_type
        )

    async def list_state_values(
        self, state_type: str, state_key: str
    ) -> tuple[tuple[str, object], ...]:
        """扫全服某个逻辑状态键，返回 (game_user_id, value)。"""
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.list_state_values, state_type, state_key
        )

    async def get_many(
        self, addresses: tuple[StateAddress, ...]
    ) -> tuple[StateSnapshot, ...]:
        self._require_initialized()
        return await asyncio.to_thread(self._store.get_many, addresses)

    async def get_location(self, game_user_id: str) -> LocationRecord | None:
        self._require_initialized()
        return await asyncio.to_thread(self._store.get_location, game_user_id)

    async def get_locations(
        self, game_user_ids: tuple[str, ...]
    ) -> tuple[LocationRecord, ...]:
        self._require_initialized()
        return await asyncio.to_thread(self._store.get_locations, game_user_ids)

    async def get_shared_entity(
        self, entity_type: str, entity_id: str
    ) -> SharedEntityRecord | None:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.get_shared_entity, entity_type, entity_id
        )

    async def get_shared_entity_by_name(
        self, entity_type: str, entity_name: str
    ) -> SharedEntityRecord | None:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.get_shared_entity_by_name, entity_type, entity_name
        )

    async def list_shared_entities(
        self, entity_type: str
    ) -> tuple[SharedEntityRecord, ...]:
        self._require_initialized()
        return await asyncio.to_thread(self._store.list_shared_entities, entity_type)

    async def get_shared_member(
        self, entity_type: str, game_user_id: str
    ) -> SharedMemberRecord | None:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.get_shared_member, entity_type, game_user_id
        )

    async def get_shared_members(
        self, entity_type: str, game_user_ids: tuple[str, ...]
    ) -> tuple[SharedMemberRecord, ...]:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.get_shared_members, entity_type, game_user_ids
        )

    async def list_shared_members(
        self, entity_type: str, entity_id: str
    ) -> tuple[SharedMemberRecord, ...]:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.list_shared_members, entity_type, entity_id
        )

    async def nearby_locations(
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
        return await asyncio.to_thread(
            self._store.nearby_locations,
            origin_xy=origin_xy,
            space_type=space_type,
            space_id=space_id,
            radius_meters=radius_meters,
            cell_size_meters=cell_size_meters,
            limit=limit,
            exclude_game_user_id=exclude_game_user_id,
        )

    async def space_locations(
        self,
        *,
        space_type: str,
        space_id: str,
        limit: int,
        exclude_game_user_id: str,
    ):
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.space_locations,
            space_type=space_type,
            space_id=space_id,
            limit=limit,
            exclude_game_user_id=exclude_game_user_id,
        )

    async def commit(self, command: TransactionCommand) -> TransactionReceipt:
        self._require_initialized()
        return await asyncio.to_thread(self._store.commit, _stamp_training_day(command))

    async def committed_payloads(self, game_user_id: str) -> tuple[Mapping[str, object], ...]:
        self._require_initialized()
        return await asyncio.to_thread(self._store.committed_payloads, game_user_id)

    async def committed_transaction(
        self, game_user_id: str, request_id: str
    ) -> CommittedTransaction | None:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.committed_transaction,
            game_user_id,
            request_id,
        )

    def close(self) -> None:
        self._initialized = False

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("核心数据库尚未初始化")


__all__ = ["DatabaseService", "replay_after_race"]
