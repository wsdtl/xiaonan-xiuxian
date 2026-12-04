"""异步核心数据库微服务门面。

双份设定：本注释 + 文档/架构/数据库核心.md。
本服务不解释角色、物品、战斗或世界 JSON。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping
from pathlib import Path

from ..service_base import InitializedService
from .contracts import (
    StorageCounts,
    CommittedTransaction,
    DatabaseStatus,
    LocationRecord,
    NearbyLocationRecord,
    SharedEntityRecord,
    SharedMemberRecord,
    StateAddress,
    StateSnapshot,
    TransactionCommand,
    TransactionReceipt,
    TransactionLogWriter,
    TransactionValidator,
)
from .storage import SQLiteStateStore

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


class DatabaseService(InitializedService):
    """为所有玩法提供异步状态读取和原子事务提交。"""

    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 5000,
                 temporary_path: str | Path | None = None,
                 log_writer: TransactionLogWriter | None = None) -> None:
        super().__init__(
            "核心数据库尚未初始化",
            "核心数据库已经初始化",
        )
        self._store = SQLiteStateStore(
            path, busy_timeout_ms=busy_timeout_ms, temporary_path=temporary_path,
            log_writer=log_writer,
        )
        self._transaction_planner = None
        self._transaction_validator: TransactionValidator | None = None

    def register_temporary(self, *, state_types=(), business_types=()) -> None:
        """领域在初始化时登记短期状态与请求归属；不生成永久副本。"""
        self._store.register_temporary(state_types=state_types, business_types=business_types)

    @property
    def path(self) -> Path:
        return self._store.path

    def initialize(self) -> DatabaseStatus:
        """启动时建表；服务运行期间不改变结构。"""

        self._require_uninitialized()
        self._store.initialize()
        self._initialized = True
        return self.status()

    def status(self) -> DatabaseStatus:
        counts = (
            self._store.counts() if self._initialized else StorageCounts(0, 0, 0, 0, 0)
        )
        return DatabaseStatus(
            initialized=self._initialized,
            path=self.path,
            state_count=counts.state_count,
            location_count=counts.location_count,
            transaction_count=counts.transaction_count,
            shared_entity_count=counts.shared_entity_count,
            shared_member_count=counts.shared_member_count,
        )

    async def get(self, address: StateAddress) -> StateSnapshot | None:
        self._require_initialized()
        return await asyncio.to_thread(self._store.get, address)

    async def iter_player_states(
        self, state_type: str, state_key: str,
    ) -> AsyncIterator[tuple[StateSnapshot, ...]]:
        """按玩家主键分批读取，供活动恢复等巡检使用。"""
        self._require_initialized()
        after = ""
        while True:
            cursor, batch = await asyncio.to_thread(
                self._store.player_state_batch, state_type, state_key, after, 512
            )
            if cursor is None:
                break
            if batch:
                yield batch
            after = cursor

    async def scan_state_types(self, state_types: tuple[str, ...]) -> tuple[StateSnapshot, ...]:
        self._require_initialized()
        return await asyncio.to_thread(self._store.scan_state_types, state_types)

    async def count_weapon_instances(self, owner: str) -> int:
        self._require_initialized()
        return await asyncio.to_thread(self._store.count_weapon_instances, owner)

    async def first_weapon_instance(self, owner: str, *, exclude: str) -> str | None:
        self._require_initialized()
        return await asyncio.to_thread(self._store.first_weapon_instance, owner, exclude)

    async def find_weapon_instances(self, owner: str, token: str, *, limit: int = -1) -> tuple[StateSnapshot, ...]:
        self._require_initialized()
        return await asyncio.to_thread(self._store.find_weapon_instances, owner, token, limit)

    async def weapon_inventory_page(
        self, owner: str, *, offset: int, limit: int, equipped_first: bool, content_descending: bool,
    ) -> tuple[str, int, tuple[StateSnapshot, ...]]:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.weapon_inventory_page, owner, offset, limit, equipped_first, content_descending
        )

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

    def set_transaction_planner(self, planner) -> None:
        """组合根注入领域计划；数据库不解释领域正文。计划与写入同锁执行。"""
        if self._transaction_planner is not None:
            raise RuntimeError("事务计划器已经设置")
        self._transaction_planner = planner

    async def commit(self, command: TransactionCommand) -> TransactionReceipt:
        self._require_initialized()
        return await asyncio.to_thread(
            self._store.commit, command, self._transaction_planner, self._transaction_validator,
        )

    def set_transaction_validator(self, validator: TransactionValidator) -> None:
        """装配事务校验器，在写入前后读取同一事务内的事实。"""
        self._require_initialized()
        if self._transaction_validator is not None:
            raise RuntimeError("事务校验器已经设置")
        self._transaction_validator = validator

    async def prune_temporary(self, *, before) -> int:
        self._require_initialized()
        return await asyncio.to_thread(self._store.prune_temporary, before=before)

    async def committed_payloads(self, game_user_id: str | None = None) -> tuple[Mapping[str, object], ...]:
        self._require_initialized()
        return await asyncio.to_thread(self._store.committed_payloads, game_user_id)

    async def iter_committed_payloads(self) -> AsyncIterator[Mapping[str, object]]:
        """分批读取回执，每批结束后释放 SQLite 读连接。"""
        self._require_initialized()
        for temporary in (False, True):
            after = 0
            while True:
                after, payloads = await asyncio.to_thread(
                    self._store.committed_payload_batch, temporary=temporary, after=after, limit=512,
                )
                if not payloads:
                    break
                for payload in payloads:
                    yield payload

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


__all__ = ["DatabaseService", "replay_after_race"]
