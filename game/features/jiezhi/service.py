"""芥子空间进入、离开与广场展示。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from game.core.data import JsonDataError, JsonDataService, require_mapping
from game.core.database import DatabaseService
from game.core.location import (
    LocationConflictError,
    LocationMoveCommand,
    LocationService,
    SpaceChangeCommand,
)
from game.core.sect import SectService
from game.core.team import TeamConflictError, TeamService
from game.core.world import LocationQuery, WorldService

from .contracts import (
    JiezhiError,
    SpaceAction,
    SpaceBuilding,
    SpaceDefinition,
    SpaceEntryResult,
    SpaceView,
)

SPACE_TYPE = "芥子空间"


class JiezhiFeature:
    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        location: LocationService,
        world: WorldService,
        sect: SectService,
        team: TeamService,
    ) -> None:
        self._data = data
        self._database = database
        self._location = location
        self._world = world
        self._sect = sect
        self._team = team
        self._definition: SpaceDefinition | None = None
        self._require_text: Mapping[str, object] | None = None
        self._actions: tuple[SpaceAction, ...] = ()

    def initialize(self) -> None:
        if self._definition is not None:
            raise RuntimeError("芥子空间玩法已经初始化")
        container = require_mapping(
            self._data.dataset("宗门芥子空间定义").get("空间"), "宗门芥子空间.空间"
        )
        raw = require_mapping(container.get("空间"), "芥子空间.空间")
        if len(raw) != 1:
            raise JsonDataError("当前组件只允许一个宗门芥子空间定义")
        key, value = next(iter(raw.items()))
        item = require_mapping(value, "芥子空间.空间.宗门园区")
        buildings = tuple(
            SpaceBuilding(
                _require_text(row.get("名称"), "空间建筑.名称"),
                _require_text(row.get("命令"), "空间建筑.命令"),
            )
            for row in _require_sequence(item.get("建筑"), "空间.建筑")
            for row in (row,)
        )
        self._definition = SpaceDefinition(
            str(key),
            _require_text(item.get("名称"), "空间.名称"),
            _require_texts(item.get("进入命令"), "空间.进入命令"),
            _require_texts(item.get("离开命令"), "空间.离开命令"),
            buildings,
            _require_texts(item.get("通用"), "空间.通用"),
        )
        self._require_text = require_mapping(
            self._data.dataset("宗门芥子空间展示").get("文本"),
            "芥子空间.展示",
        )
        rows = self._data.dataset("宗门芥子空间按钮").get("按钮")
        self._actions = tuple(
            SpaceAction(
                str(row["编号"]),
                str(row["名称"]),
                str(row["命令"]),
                str(row["行为"]),
                str(row["样式"]),
            )
            for row in _require_sequence(rows, "空间按钮")
            for row in (row,)
        )

    def definition(self) -> SpaceDefinition:
        if self._definition is None:
            raise RuntimeError("芥子空间玩法尚未初始化")
        return self._definition

    def actions(self) -> tuple[SpaceAction, ...]:
        return self._actions

    def text(self, key: str) -> str:
        if self._require_text is None:
            raise RuntimeError("芥子空间玩法尚未初始化")
        value = self._require_text.get(key)
        if not isinstance(value, str):
            raise JiezhiError("空间文案缺失")
        return value

    def error(self, code: str) -> str:
        if self._require_text is None:
            return code
        errors = self._require_text.get("错误")
        if isinstance(errors, Mapping) and isinstance(errors.get(code), str):
            return str(errors[code])
        return code

    async def current(self, game_user_id: str):
        return await self._location.current(game_user_id)

    async def in_own_space(self, game_user_id: str) -> bool:
        member = await self._sect.membership(game_user_id)
        if member is None:
            return False
        sect = await self._sect.sect(member.sect_id)
        current = await self._location.current(game_user_id)
        return (
            sect is not None
            and current.space_type == SPACE_TYPE
            and current.space_id == sect.space_id
        )

    async def view(self, game_user_id: str) -> SpaceView:
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise JiezhiError("未入宗门")
        sect = await self._sect.sect(member.sect_id)
        if sect is None:
            raise JiezhiError("空间不存在")
        if not await self.in_own_space(game_user_id):
            raise JiezhiError("无空间")
        definition = self.definition()
        return SpaceView(
            sect.name,
            sect.space_name,
            definition.buildings,
            definition.general_commands,
        )

    async def enter(self, game_user_id: str, request_id: str) -> SpaceEntryResult:
        current = await self._location.current(game_user_id)
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise JiezhiError("未入宗门")
        if current.space_type != "地表":
            sect = await self._sect.sect(member.sect_id)
            if (
                sect is not None
                and current.space_type == SPACE_TYPE
                and current.space_id == sect.space_id
            ):
                view = await self.view(game_user_id)
                return SpaceEntryResult(
                    "进入", view.sect_name, view.space_name, self._place_name(current)
                )
            raise JiezhiError("他宗空间")

        leader, participants, team = await self._group(game_user_id)
        leader_member = await self._sect.membership(leader)
        if leader_member is None:
            raise JiezhiError("队长无宗门")
        sect = await self._sect.sect(leader_member.sect_id)
        if sect is None:
            raise JiezhiError("空间不存在")
        admitted: list[str] = []
        rejected: list[str] = []
        for participant in participants:
            other = await self._sect.membership(participant)
            if other is not None and other.sect_id == sect.sect_id:
                admitted.append(participant)
            else:
                rejected.append(participant)
        if not admitted:
            raise JiezhiError("无空间")
        if team:
            for target in rejected:
                try:
                    await self._team.kick(
                        leader, target, f"{request_id }:kick:{target }"
                    )
                except TeamConflictError as exc:
                    raise JiezhiError(str(exc)) from exc
                await self._drop_at_anchor(
                    target, sect.anchor_xy, f"{request_id }:drop:{target }"
                )
        elif rejected:
            raise JiezhiError("队员无权限")
        try:
            changed = await self._location.change_space(
                SpaceChangeCommand(
                    game_user_id,
                    request_id,
                    tuple(admitted),
                    SPACE_TYPE,
                    sect.space_id,
                )
            )
        except LocationConflictError as exc:
            raise JiezhiError(str(exc)) from exc
        return SpaceEntryResult(
            "进入",
            sect.name,
            sect.space_name,
            self._place_name(current),
            tuple(admitted),
            (),
            tuple(rejected),
            changed.replayed,
        )

    async def leave(self, game_user_id: str, request_id: str) -> SpaceEntryResult:
        current = await self._location.current(game_user_id)
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise JiezhiError("未入宗门")
        sect = await self._sect.sect(member.sect_id)
        if (
            sect is None
            or current.space_type != SPACE_TYPE
            or current.space_id != sect.space_id
        ):
            raise JiezhiError("离开失败")
        leader, participants, _ = await self._group(game_user_id)
        try:
            changed = await self._location.change_space(
                SpaceChangeCommand(
                    game_user_id,
                    request_id,
                    tuple(participants),
                    "地表",
                    "",
                )
            )
        except LocationConflictError as exc:
            raise JiezhiError(str(exc)) from exc
        return SpaceEntryResult(
            "离开",
            sect.name,
            sect.space_name,
            self._place_name(current),
            (),
            tuple(participants),
            (),
            changed.replayed,
        )

    async def can_join_sect_alone(self, game_user_id: str) -> bool:
        return (
            await self._team.membership(game_user_id) is None
            and await self._sect.follow_membership(game_user_id) is None
        )

    async def evict_own_sect(self, game_user_id: str, request_id: str) -> None:
        member = await self._sect.membership(game_user_id)
        if member is None:
            return
        sect = await self._sect.sect(member.sect_id)
        if sect is not None:
            await self.evict_sect(sect.space_id, request_id)

    async def evict_user(self, game_user_id: str, request_id: str) -> None:
        current = await self._location.current(game_user_id)
        if current.space_type == "地表":
            return
        await self._location.change_space(
            SpaceChangeCommand(game_user_id, request_id, (game_user_id,), "地表", "")
        )

    async def evict_sect(self, space_id: str, request_id: str) -> None:
        records = await self._database.space_locations(
            space_type=SPACE_TYPE,
            space_id=space_id,
            limit=10_000,
            exclude_user_id="__none__",
        )
        for record in records:
            await self._location.change_space(
                SpaceChangeCommand(
                    record.game_user_id,
                    f"{request_id }:{record .game_user_id }",
                    (record.game_user_id,),
                    "地表",
                    "",
                )
            )

    async def _group(self, game_user_id: str) -> tuple[str, tuple[str, ...], bool]:
        membership = await self._team.membership(game_user_id)
        if membership is not None:
            if membership.game_user_id != membership.team.leader_user_id:
                raise JiezhiError("队员无权限")
            return (
                membership.team.leader_user_id,
                tuple(membership.team.member_user_ids),
                True,
            )
        follow = await self._sect.follow_membership(game_user_id)
        if follow is not None:
            if follow.leader_user_id != game_user_id:
                raise JiezhiError("不是宗主")
            return follow.leader_user_id, tuple(follow.member_user_ids), False
        return game_user_id, (game_user_id,), False

    async def _drop_at_anchor(
        self, game_user_id: str, anchor: tuple[int, int], request_id: str
    ) -> None:
        current = await self._location.current(game_user_id)
        if current.space_type != "地表":
            await self._location.change_space(
                SpaceChangeCommand(
                    game_user_id, request_id, (game_user_id,), "地表", ""
                )
            )
            current = await self._location.current(game_user_id)
        if current.xy == anchor:
            return
        try:
            await self._location.move(
                LocationMoveCommand(game_user_id, request_id, current.xy, anchor)
            )
        except Exception as exc:
            raise JiezhiError(str(exc)) from exc

    def _place_name(self, current) -> str:
        if current.space_type == "地表":
            return self._world.locate(LocationQuery(xy=current.xy)).location_name
        return self.definition().name


def _require_text(value: object, label: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        raise JsonDataError(f"{label }不能为空")
    return normalized


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    return tuple(_require_text(item, label) for item in _require_sequence(value, label))


def _require_sequence(value: object, label: str) -> tuple[object, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是数组")
    return tuple(value)


__all__ = ["JiezhiFeature", "SPACE_TYPE"]
