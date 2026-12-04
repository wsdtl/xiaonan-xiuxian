"""芥子空间进入、离开与广场展示。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, replace

from launch import logger
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, nonempty_text, require_mapping
from plugins.xiuxian.game.core.database import DatabaseService, StateMutation, SharedMemberMutation, StateConflictError, IdempotencyConflictError, TransactionCommand
from plugins.xiuxian.game.core.location import (
    LocationConflictError,
    LocationMissingError,
    LocationService,
    SpaceChangeCommand,
)
from plugins.xiuxian.game.core.sect import SectService, SectError
from plugins.xiuxian.game.core.action_group import ActionGroupService, ActionGroupError
from plugins.xiuxian.game.core.team import TeamConflictError, TeamService
from plugins.xiuxian.game.core.world import LocationQuery, WorldService
from plugins.xiuxian.game.features.button_definitions import button_command

from .failures import (
    FellowsChanged, LeaveFailed, MemberNoPermission, NoSpace, NotMember, OtherSectSpace, SpaceMissing, SpaceRequestConflict, SpaceUnknown,
)
from .contracts import (
    JiezhiError,
    SpaceAction,
    SpaceBuilding,
    SpaceDefinition,
    SpaceDenial,
    SpaceEntryResult,
    SpaceView,
)

SPACE_TYPE = "芥子空间"
_SECT_MANAGEMENT = frozenset({
    "创建", "邀请", "拒绝", "逐出", "任命长老", "罢免长老", "转让", "解散",
})


class JiezhiFeature:
    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        location: LocationService,
        world: WorldService,
        sect: SectService,
        team: TeamService,
        action_group: ActionGroupService,
    ) -> None:
        self._data = data
        self._database = database
        self._location = location
        self._world = world
        self._sect = sect
        self._team = team
        self._action_group = action_group
        self._definition: SpaceDefinition | None = None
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
                _require_text(button_command(row), "空间建筑.命令"),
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
        rows = self._data.dataset("宗门芥子空间按钮").get("按钮")
        self._actions = tuple(
            SpaceAction(
                str(row["编号"]),
                _require_text(row.get("命令"), "空间按钮.命令"),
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

    async def authorize_command_space(
        self, game_user_id: str, request_id: str, *, policy: str, operation: str
    ) -> SpaceDenial | None:
        try:
            if request_id and await self._database.committed_transaction(game_user_id, request_id) is not None:
                # 业务入口仍须核验原意图。回放不触发新的移动。
                return None
            current = await self.current(game_user_id)
            if policy == "地表":
                return None if current.space_type == "地表" else SpaceDenial("not_surface")
            if policy == "宗门根" and operation in _SECT_MANAGEMENT:
                return None
            if current.space_type != "地表":
                if not await self.in_own_space(game_user_id):
                    return SpaceDenial("not_own_space")
                return None
            await self.enter(game_user_id, f"{request_id}:space")
        except LocationMissingError:
            return SpaceDenial("missing_location")
        except JiezhiError as exc:
            if policy == "宗门根" and exc.code in {"未入宗门", "无空间"}:
                return None
            return SpaceDenial("enter_failed", exc)
        except Exception:  # noqa: BLE001 - 空间路由失败返回拒绝，不中断命令
            logger.exception("宗门空间路由失败，账号={}，请求={}，策略={}", game_user_id, request_id, policy)
            return SpaceDenial("enter_failed")
        return None

    async def view(self, game_user_id: str) -> SpaceView:
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        sect = await self._sect.sect(member.sect_id)
        if sect is None:
            raise SpaceMissing()
        if not await self.in_own_space(game_user_id):
            raise NoSpace()
        definition = self.definition()
        return SpaceView(
            sect.name,
            sect.space_name,
            definition.buildings,
            definition.general_commands,
        )

    async def enter(self, game_user_id: str, request_id: str) -> SpaceEntryResult:
        return await self._change_space(game_user_id, request_id, entering=True)

    async def leave(self, game_user_id: str, request_id: str) -> SpaceEntryResult:
        return await self._change_space(game_user_id, request_id, entering=False)

    async def _space_replay(self, game_user_id: str, request_id: str, business: str) -> SpaceEntryResult | None:
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is None:
            return None
        if committed.receipt.business_type != business:
            raise SpaceRequestConflict()
        value = committed.payload["结果"]
        return SpaceEntryResult(value["action"], value["sect_name"], value["space_name"], value["place_name"],
                                tuple(value["entered"]), tuple(value["left"]), tuple(value["kicked"]), True)

    async def _change_space(self, game_user_id: str, request_id: str, *, entering: bool) -> SpaceEntryResult:
        business = "宗门空间:进入" if entering else "宗门空间:离开"
        replay = await self._space_replay(game_user_id, request_id, business)
        if replay is not None:
            return replay
        try:
            group = await self._action_group.resolve(game_user_id)
            checks = await self._action_group.plan_guard(group, "自主空闲或休息且可行动")
            participants = group.participant_user_ids
            sect, admitted, rejected, access = await self._sect.plan_space_access(game_user_id, participants)
            current = await self._location.current(game_user_id)
            if entering:
                if current.space_type != "地表" and (current.space_type != SPACE_TYPE or current.space_id != sect.space_id):
                    raise OtherSectSpace()
                if rejected and group.mode != "team":
                    raise MemberNoPermission()
                changes = await self._location.plan_space_entry(
                    SpaceChangeCommand(
                        owner_user_id=game_user_id,
                        request_id=request_id,
                        participant_user_ids=participants,
                        space_type=SPACE_TYPE,
                        space_id=sect.space_id,
                    ),
                    rejected,
                    sect.anchor_xy,
                )
                members = await self._team.plan_exclude_members(game_user_id, rejected, request_id) if rejected else ()
                result = SpaceEntryResult("进入", sect.name, sect.space_name, self._place_name(current), admitted, (), rejected)
            else:
                if current.space_type != SPACE_TYPE or current.space_id != sect.space_id or rejected:
                    raise LeaveFailed()
                changes = await self._location.plan_space_change(
                    SpaceChangeCommand(
                        owner_user_id=game_user_id,
                        request_id=request_id,
                        participant_user_ids=participants,
                        space_type="地表",
                        space_id="",
                    ),
                )
                members = ()
                result = SpaceEntryResult("离开", sect.name, sect.space_name, self._place_name(current), (), participants)
            operations = list(members) + list(changes) + list(access)
            for check in checks:
                if isinstance(check, StateMutation):
                    matched = next((v for v in operations if isinstance(v, StateMutation)
                        and (v.game_user_id, v.state_type, v.state_key)
                        == (check.game_user_id, check.state_type, check.state_key)), None)
                elif isinstance(check, SharedMemberMutation):
                    matched = next((v for v in operations if isinstance(v, SharedMemberMutation)
                        and (v.entity_type, v.game_user_id) == (check.entity_type, check.game_user_id)), None)
                else:
                    matched = next((v for v in operations if type(v) is type(check)
                        and (v.entity_type, v.entity_id) == (check.entity_type, check.entity_id)), None)
                if matched is None:
                    operations.append(check)
                elif matched.expected_version != check.expected_version:
                    raise StateConflictError("同行成员状态已经变化")
            receipt = await self._database.commit(TransactionCommand(game_user_id, request_id, business, tuple(operations), {"结果": asdict(result)}))
            if receipt.replayed:
                return replace(result, replayed=True)
        except (StateConflictError, IdempotencyConflictError) as exc:
            replay = await self._space_replay(game_user_id, request_id, business)
            if replay is not None:
                return replay
            raise FellowsChanged() from exc
        except ActionGroupError as exc:
            raise SpaceUnknown() from exc
        except SectError as exc:
            raise NotMember() if exc.code == "not_member" else FellowsChanged() from exc
        except (TeamConflictError, LocationConflictError) as exc:
            raise FellowsChanged() from exc
        return result

    async def can_join_sect_alone(self, game_user_id: str) -> bool:
        return (
            await self._team.membership(game_user_id) is None
            and await self._sect.follow_membership(game_user_id) is None
        )

    def _place_name(self, current) -> str:
        if current.space_type == "地表":
            return self._world.locate(LocationQuery(xy=current.xy)).location_name
        return self.definition().name


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=JsonDataError)


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    return tuple(_require_text(item, label) for item in _require_sequence(value, label))


def _require_sequence(value: object, label: str) -> tuple[object, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是数组")
    return tuple(value)


__all__ = ["JiezhiFeature", "SPACE_TYPE"]
