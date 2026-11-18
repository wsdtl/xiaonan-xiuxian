"""由位置 JSON 规则驱动的玩家地表位置服务。"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping

from game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    positive_int,
)
from game.core.database import (
    DatabaseService,
    DatabaseMutation,
    LocationMutation,
    StateConflictError,
    IdempotencyConflictError,
    StateMutation,
    TransactionCommand,
)
from game.core.world import JourneyQuery, LocationQuery, WorldService

from .contracts import (
    GroupLocationMoveCommand,
    GroupLocationMoveResult,
    LocationConflictError,
    LocationMissingError,
    LocationMoveCommand,
    LocationMoveResult,
    LocationServiceStatus,
    NearbyPlayerCandidates,
    NearbyPlayerLocation,
    PlayerLocation,
    SpaceChangeCommand,
    SpaceChangeResult,
)


class LocationService:
    """拥有玩家地表位置写权限和空间范围查询权的唯一核心服务。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        world: WorldService,
    ) -> None:
        self._data = data
        self._database = database
        self._world = world
        self._initialized = False
        self._radius_meters = 0
        self._page_size = 0
        self._visible_limit = 0
        self._candidate_limit = 0
        self._cell_size_meters = 0

    def initialize(self) -> LocationServiceStatus:
        if self._initialized:
            raise RuntimeError("玩家位置核心微服务已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于玩家位置服务启动")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于玩家位置服务启动")
        if not self._world.status().initialized:
            raise RuntimeError("世界核心必须先于玩家位置服务启动")
        rules = self._data.dataset("位置页面规则")
        nearby = rules.get("附近")
        if not isinstance(nearby, Mapping):
            raise JsonDataError("位置规则缺少附近.json")
        cultivators = require_mapping(nearby.get("修士"), "附近.修士")
        self._radius_meters = positive_int(
            cultivators.get("范围米数"), "附近.修士.范围米数"
        )
        self._page_size = positive_int(
            cultivators.get("每页数量"), "附近.修士.每页数量"
        )
        self._visible_limit = positive_int(
            cultivators.get("最多可见数量"), "附近.修士.最多可见数量"
        )
        self._candidate_limit = positive_int(
            cultivators.get("最多候选数量"), "附近.修士.最多候选数量"
        )
        if self._page_size > self._visible_limit:
            raise JsonDataError("附近修士每页数量不能超过最多可见数量")
        if self._visible_limit > self._candidate_limit:
            raise JsonDataError("附近修士最多可见数量不能超过最多候选数量")
        self._cell_size_meters = self._world.map_view().cell_size_meters
        self._initialized = True
        return self.status()

    def status(self) -> LocationServiceStatus:
        location_count = (
            self._database.status().location_count if self._initialized else 0
        )
        return LocationServiceStatus(
            initialized=self._initialized,
            player_count=location_count,
            nearby_radius_meters=self._radius_meters,
            nearby_page_size=self._page_size,
            nearby_visible_limit=self._visible_limit,
        )

    def initial_mutation(
        self, game_user_id: str, xy: tuple[int, int]
    ) -> LocationMutation:
        self._require_initialized()
        normalized_user_id = _require_text(game_user_id, "game_user_id")
        validated = self._world.locate(LocationQuery(xy=_xy(xy))).xy
        return LocationMutation(normalized_user_id, validated, 0)

    async def current(self, game_user_id: str) -> PlayerLocation:
        self._require_initialized()
        normalized_user_id = _require_text(game_user_id, "game_user_id")
        record = await self._database.get_location(normalized_user_id)
        if record is None:
            raise LocationMissingError("人物缺少地表位置")
        return _surface(record)

    async def current_many(
        self, user_ids: tuple[str, ...]
    ) -> tuple[PlayerLocation, ...]:
        """批量读一批人物的当前位置，语义与逐个 `current` 等价。

        一条连接读完；**任一人没有位置就抛同一句话的 `LocationMissingError`**
        （逐个读时也是在缺位置的那个人身上抛），返回值顺序与输入一致。
        """

        self._require_initialized()
        normalized = tuple(_require_text(value, "game_user_id") for value in user_ids)
        records = {
            record.game_user_id: record
            for record in await self._database.get_locations(normalized)
        }
        values: list[PlayerLocation] = []
        for game_user_id in normalized:
            record = records.get(game_user_id)
            if record is None:
                raise LocationMissingError("人物缺少地表位置")
            values.append(_surface(record))
        return tuple(values)

    async def nearby_players(self, game_user_id: str) -> NearbyPlayerCandidates:
        self._require_initialized()
        origin = await self.current(game_user_id)
        if origin.space_type != "地表":
            records = await self._database.space_locations(
                space_type=origin.space_type,
                space_id=origin.space_id,
                limit=self._candidate_limit + 1,
                exclude_game_user_id=origin.game_user_id,
            )
            limit_reached = len(records) > self._candidate_limit
            values = tuple(
                NearbyPlayerLocation(
                    value.game_user_id,
                    value.xy,
                    0,
                    value.space_type,
                    value.space_id,
                )
                for value in records[: self._candidate_limit]
            )
            return NearbyPlayerCandidates(
                origin=origin,
                values=values,
                candidate_limit_reached=limit_reached,
                page_size=self._page_size,
                visible_limit=self._visible_limit,
            )
        records = await self._database.nearby_locations(
            origin_xy=origin.xy,
            space_type=origin.space_type,
            space_id=origin.space_id,
            radius_meters=self._radius_meters,
            cell_size_meters=self._cell_size_meters,
            limit=self._candidate_limit + 1,
            exclude_game_user_id=origin.game_user_id,
        )
        limit_reached = len(records) > self._candidate_limit
        origin_altitude = self._world.locate(LocationQuery(xy=origin.xy)).altitude
        values: list[NearbyPlayerLocation] = []
        for value in records[: self._candidate_limit]:
            altitude = self._world.locate(LocationQuery(xy=value.xy)).altitude
            distance_squared = (
                value.horizontal_distance_squared_meters
                + (altitude - origin_altitude) ** 2
            )
            if distance_squared <= self._radius_meters**2:
                values.append(
                    NearbyPlayerLocation(
                        value.game_user_id,
                        value.xy,
                        distance_squared,
                        value.space_type,
                        value.space_id,
                    )
                )
        values.sort(
            key=lambda value: (
                value.distance_squared_meters,
                value.xy,
                value.game_user_id,
            )
        )
        return NearbyPlayerCandidates(
            origin=origin,
            values=tuple(values),
            candidate_limit_reached=limit_reached,
            page_size=self._page_size,
            visible_limit=self._visible_limit,
        )

    @staticmethod
    def same_place(first: object, second: object) -> bool:
        first_type = str(getattr(first, "space_type", "地表"))
        second_type = str(getattr(second, "space_type", "地表"))
        if first_type != second_type:
            return False
        if first_type != "地表":
            return str(getattr(first, "space_id", "")) == str(
                getattr(second, "space_id", "")
            )
        return tuple(getattr(first, "xy", ())) == tuple(getattr(second, "xy", ()))

    async def plan_space_change(self, command: SpaceChangeCommand) -> tuple[LocationMutation, ...]:
        self._require_initialized()
        owner = _require_text(command.owner_user_id, "owner_user_id")
        participants = tuple(_require_text(v, "participant_user_id") for v in command.participant_user_ids)
        if not participants or participants[0] != owner or len(set(participants)) != len(participants):
            raise ValueError("空间变更参与者顺序无效")
        space_type = _require_text(command.space_type, "space_type")
        space_id = str(command.space_id or "").strip()
        if (space_type == "地表") != (not space_id):
            raise ValueError("空间类型与空间编号不一致")
        currents = await self.current_many(participants)
        if any(not self.same_place(currents[0], value) for value in currents):
            raise LocationConflictError("参与用户不在同一地点或空间")
        return tuple(LocationMutation(v.game_user_id, v.xy, v.version, space_type, space_id) for v in currents)

    async def plan_space_entry(self, command: SpaceChangeCommand, excluded: tuple[str, ...], anchor: tuple[int, int]) -> tuple[LocationMutation, ...]:
        destination = self._world.locate(LocationQuery(xy=anchor)).xy
        operations = await self.plan_space_change(command)
        return tuple(LocationMutation(v.game_user_id, destination, v.expected_version)
                     if v.game_user_id in excluded else v for v in operations)

    async def plan_evict_space(self, space_id: str, participants: tuple[str, ...] | None = None) -> tuple[LocationMutation, ...]:
        self._require_initialized()
        if participants is None:
            records = await self._database.space_locations(
                space_type="芥子空间", space_id=space_id, limit=10_000, exclude_game_user_id="__none__")
            currents = await self.current_many(tuple(v.game_user_id for v in records))
        else:
            currents = await self.current_many(participants)
        return tuple(LocationMutation(v.game_user_id, v.xy, v.version) for v in currents
                     if v.space_type == "芥子空间" and v.space_id == space_id)

    async def change_space(self, command: SpaceChangeCommand) -> SpaceChangeResult:
        self._require_initialized()
        owner = _require_text(command.owner_user_id, "owner_user_id")
        request = _require_text(command.request_id, "request_id")
        participants = command.participant_user_ids
        business = "进入芥子空间" if command.space_type != "地表" else "离开芥子空间"
        payload = {"空间类型": command.space_type, "空间编号": command.space_id, "参与者": list(participants)}
        committed = await self._database.committed_transaction(owner, request)
        if committed is not None:
            if committed.receipt.business_type != business or (committed.payload["空间类型"] != command.space_type
                    or committed.payload["空间编号"] != command.space_id
                    or tuple(committed.payload["参与者"]) != participants):
                raise LocationConflictError("请求编号已经用于其他空间变更")
            return SpaceChangeResult(owner, participants, command.space_type, command.space_id, True)
        operations = await self.plan_space_change(command)
        try:
            receipt = await self._database.commit(TransactionCommand(owner, request, business, operations, payload))
        except (StateConflictError, IdempotencyConflictError) as exc:
            committed = await self._database.committed_transaction(owner, request)
            if committed is None or committed.receipt.business_type != business or (committed.payload["空间类型"] != command.space_type
                    or committed.payload["空间编号"] != command.space_id
                    or tuple(committed.payload["参与者"]) != participants):
                raise LocationConflictError("空间变更前位置已经改变") from exc
            return SpaceChangeResult(owner, participants, command.space_type, command.space_id, True)
        return SpaceChangeResult(owner, participants, command.space_type, command.space_id, receipt.replayed)

    async def plan_rendezvous(
        self, game_user_id: str, leader_user_id: str, realm_id: str
    ) -> tuple[LocationMutation, ...]:
        """先验证正式行路可达性，返回接收者移动与领队位置的同事务版本核验。"""
        self._require_initialized()
        origin, leader = await self.current_many((game_user_id, leader_user_id))
        if not self.same_place(origin, leader):
            if origin.space_type != "地表" or leader.space_type != "地表":
                raise LocationConflictError("不同空间不能直接会合")
            try:
                self._world.plan_journey(JourneyQuery(
                    origin.xy, LocationQuery(xy=leader.xy), realm_id))
            except (JsonDataError, ValueError) as exc:
                raise LocationConflictError("无法沿正式行路抵达领队") from exc
        return (
            LocationMutation(origin.game_user_id, leader.xy, origin.version,
                             leader.space_type, leader.space_id),
            LocationMutation(leader.game_user_id, leader.xy, leader.version,
                             leader.space_type, leader.space_id),
        )

    async def move(self, command: LocationMoveCommand) -> LocationMoveResult:
        self._require_initialized()
        game_user_id = _require_text(command.game_user_id, "game_user_id")
        request_id = _require_text(command.request_id, "request_id")
        current = await self.current(game_user_id)
        if current.space_type != "地表":
            raise LocationConflictError("芥子空间内不能行路")
        expected = self._world.locate(
            LocationQuery(xy=_xy(command.expected_origin_xy))
        ).xy
        destination = self._world.locate(
            LocationQuery(xy=_xy(command.destination_xy))
        ).xy
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "人物行路":
                raise LocationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "人物行路回执")
            if (
                _payload_xy(payload.get("起点"), "人物行路回执.起点") != expected
                or _payload_xy(payload.get("终点"), "人物行路回执.终点") != destination
            ):
                raise LocationConflictError("请求编号已经用于其他行路")
            return LocationMoveResult(
                game_user_id, expected, destination, expected != destination, True
            )
        current = await self.current(game_user_id)
        if current.space_type != "地表":
            raise LocationConflictError("非地表空间不能执行世界行路")
        if current.xy == destination:
            return LocationMoveResult(
                game_user_id, current.xy, destination, False, False
            )
        if current.xy != expected:
            raise LocationConflictError(
                f"人物位置已经改变：预期 {expected }，当前 {current .xy }"
            )
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id=game_user_id,
                    request_id=request_id,
                    business_type="人物行路",
                    operations=(
                        LocationMutation(game_user_id, destination, current.version),
                    ),
                    payload={"起点": list(current.xy), "终点": list(destination)},
                )
            )
        except StateConflictError as exc:
            raise LocationConflictError("人物位置在行路结算前已经改变") from exc
        return LocationMoveResult(
            game_user_id,
            current.xy,
            destination,
            True,
            receipt.replayed,
        )

    async def move_many(
        self, command: GroupLocationMoveCommand, *, guard_operations: tuple[DatabaseMutation, ...]
    ) -> GroupLocationMoveResult:
        """校验所有同行者仍在起点，并在一次事务中移动全部位置。"""

        self._require_initialized()
        owner = _require_text(command.owner_user_id, "owner_user_id")
        request_id = _require_text(command.request_id, "request_id")
        participants = tuple(
            _require_text(value, "participant_user_id")
            for value in command.participant_user_ids
        )
        if not participants or participants[0] != owner:
            raise ValueError("同行玩家顺序必须以发起者开头")
        if len(participants) != len(set(participants)):
            raise ValueError("同行玩家不能重复")
        current_owner = await self.current(owner)
        if current_owner.space_type != "地表":
            raise LocationConflictError("芥子空间内不能行路")
        expected = self._world.locate(
            LocationQuery(xy=_xy(command.expected_origin_xy))
        ).xy
        destination = self._world.locate(
            LocationQuery(xy=_xy(command.destination_xy))
        ).xy
        committed = await self._database.committed_transaction(owner, request_id)
        if committed is not None:
            expected_type = "集体行路" if len(participants) > 1 else "人物行路"
            if committed.receipt.business_type != expected_type:
                raise LocationConflictError("请求编号已经用于其他操作")
            payload = require_mapping(committed.payload, "同行行路回执")
            if (
                _payload_xy(payload.get("起点"), "同行行路回执.起点") != expected
                or _payload_xy(payload.get("终点"), "同行行路回执.终点") != destination
                or tuple(payload.get("同行玩家") or ()) != participants
            ):
                raise LocationConflictError("请求编号已经用于其他行路")
            return GroupLocationMoveResult(
                owner,
                participants,
                expected,
                destination,
                expected != destination,
                True,
            )
        currents = await asyncio.gather(
            *(self.current(game_user_id) for game_user_id in participants)
        )
        if any(current.space_type != "地表" for current in currents):
            raise LocationConflictError("非地表空间不能执行世界行路")
        if any(current.xy != expected for current in currents):
            raise LocationConflictError("参与用户已经不在同一出发位置")
        if expected == destination:
            return GroupLocationMoveResult(
                owner, participants, expected, destination, False, False
            )
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id=owner,
                    request_id=request_id,
                    business_type="集体行路" if len(participants) > 1 else "人物行路",
                    operations=tuple(
                        LocationMutation(game_user_id, destination, current.version)
                        for game_user_id, current in zip(
                            participants, currents, strict=True
                        )
                    ) + guard_operations,
                    payload={
                        "起点": list(expected),
                        "终点": list(destination),
                        "同行玩家": list(participants),
                    },
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            replay = await self.committed_move_many(owner, request_id, participants)
            if replay is not None and replay.origin_xy == expected and replay.destination_xy == destination:
                return replay
            raise LocationConflictError("同行位置或准入在行路结算前已经改变") from exc
        return GroupLocationMoveResult(
            owner,
            participants,
            expected,
            destination,
            True,
            receipt.replayed,
        )

    async def committed_move_many(
        self,
        owner_user_id: str,
        request_id: str,
        participant_user_ids: tuple[str, ...] | None = None,
    ) -> GroupLocationMoveResult | None:
        """只读已提交的同行行路回执；供行路玩法在重新规划前回放。"""

        owner = _require_text(owner_user_id, "owner_user_id")
        request = _require_text(request_id, "request_id")
        committed = await self._database.committed_transaction(owner, request)
        if committed is None:
            return None
        if committed.receipt.business_type not in {"集体行路", "人物行路"}:
            raise LocationConflictError("请求编号已经用于其他操作")
        payload = require_mapping(committed.payload, "同行行路回执")
        participants = tuple(_require_text(value, "participant_user_id") for value in payload["同行玩家"])
        if not participants or participants[0] != owner or len(participants) != len(set(participants)):
            raise LocationConflictError("同行行路回执参与者无效")
        origin = _payload_xy(payload.get("起点"), "同行行路回执.起点")
        destination = _payload_xy(payload.get("终点"), "同行行路回执.终点")
        if participant_user_ids is not None and participants != participant_user_ids:
            raise LocationConflictError("请求编号已经用于其他行路")
        return GroupLocationMoveResult(
            owner, participants, origin, destination, origin != destination, True
        )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("玩家位置核心微服务尚未初始化")


def _surface(record: object) -> PlayerLocation:
    """读取玩家位置事实。"""

    space_type = str(getattr(record, "space_type", "地表"))
    space_id = str(getattr(record, "space_id", ""))
    return PlayerLocation(
        str(getattr(record, "game_user_id")),
        tuple(getattr(record, "xy")),
        int(getattr(record, "version")),
        str(getattr(record, "updated_at")),
        space_type,
        space_id,
    )


def _require_text(value: object, label: str) -> str:
    normalized = str(value or "").strip()
    if not normalized or normalized != value:
        raise ValueError(f"{label }必须是无首尾空白的非空字符串")
    return normalized


def _payload_xy(value: object, label: str) -> tuple[int, int]:
    try:
        return _xy(value)
    except (TypeError, ValueError) as exc:
        raise LocationConflictError(f"{label }无效") from exc


def _xy(value: object) -> tuple[int, int]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or any(isinstance(item, bool) or not isinstance(item, int) for item in value)
    ):
        raise ValueError("xy必须是两个整数")
    return int(value[0]), int(value[1])


__all__ = ["LocationService"]
