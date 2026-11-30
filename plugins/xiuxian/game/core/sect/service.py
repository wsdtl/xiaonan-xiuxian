"""由 JSON 驱动的宗门主体与成员关系核心。"""

from __future__ import annotations

from collections.abc import Sequence
from contextvars import ContextVar
from functools import wraps
from inspect import signature
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from plugins.xiuxian.game.core.activity_shared import utc
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    materialize,
    require_mapping,
    positive_int,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    IdempotencyConflictError,
    SharedConstraintError,
    SharedEntityMutation,
    SharedMemberMutation,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateConflictError
from plugins.xiuxian.game.core.location import LocationService

from .contracts import (
    PublicSectFollowState,
    SectConflictError,
    SectError,
    SectFollowMembership,
    SectFollowSnapshot,
    SectInvitation,
    SectMember,
    SectServiceStatus,
    SectSnapshot,
)
from .failures import (
    ActorBusy, AlreadyMember, CannotInviteSelf, CannotRemoveLeader, CannotTransferSelf, ElderMustBeRemovedFirst, EntranceOccupied, InvitationExpired, InvitationMissing, LeaderCannotLeave, NameInvalid, NameOccupied, NotAtPark, NotInCave, NotLeader, NotMember, NotOfficer, NotSameLocation, NotSurface, PendingInvitationExists, SectChanged, StorageNotEmpty, TargetAlreadyMember, TargetAmbiguous, TargetBusy, TargetMissing, TargetNotDisciple, TargetNotElder, TargetNotFound, TargetNotMember,
)

ENTITY_TYPE = "宗门"
FOLLOW_ENTITY_TYPE = "宗门同行"
INVITATION_STATE = "sect_invite"
MAIN_KEY = "main"


_REQUEST_INTENT = ContextVar("sect_request_intent", default=None)


def _replayable(method):
    """宗门写入口统一先查原意图；嵌套编排保留最外层操作归属。"""
    parameters = signature(method)
    @wraps(method)
    async def run(self, *args, **kwargs):
        values = parameters.bind(self, *args, **kwargs).arguments
        user = values.get("game_user_id", values.get("inviter"))
        request = values["request_id"]
        intent = {"操作": method.__name__, "参数": {
            key: list(value) if isinstance(value, tuple) else value
            for key, value in values.items() if key in {"target", "name", "anchor_xy"}}}
        active = _REQUEST_INTENT.get()
        if active is not None and active[:3] == (id(self), user, request):
            return await method(self, *args, **kwargs)
        saved = await self.committed_operation(user, request, intent)
        if saved is not None:
            return self._operation_result(saved)
        token = _REQUEST_INTENT.set((id(self), user, request, intent))
        try:
            try:
                result = await method(self, *args, **kwargs)
            except Exception:
                saved = await self.committed_operation(user, request, intent)
                if saved is None:
                    raise
                return self._operation_result(saved)
            saved = await self.committed_operation(user, request, intent)
            return self._operation_result(saved) if saved is not None else result
        finally:
            _REQUEST_INTENT.reset(token)
    return run


class SectService:

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        player_state: PlayerStateService,
        location: LocationService,
    ) -> None:
        self._data = data
        self._database = database
        self._player_state = player_state
        self._location = location
        self._initialized = False
        self._maximum_followers = 0
        self._invitation_seconds = 0
        self._guard_rule = ""
        self._leader_role = ""
        self._elder_role = ""
        self._disciple_role = ""
        self._officer_roles: frozenset[str] = frozenset()
        self._name_min = 0
        self._name_max = 0
        self._name_pattern = ""
        self._space_name_suffix = ""

    def initialize(self) -> SectServiceStatus:
        if self._initialized:
            raise RuntimeError("宗门核心微服务已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于宗门核心启动")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于宗门核心启动")
        self._database.register_temporary(
            state_types=(INVITATION_STATE,), business_types=("宗门邀请", "拒绝宗门邀请"),
        )
        rule = require_mapping(
            self._data.dataset("宗门创造规则").get("宗门"), "宗门.json"
        )
        name = require_mapping(rule.get("名称"), "宗门.名称")
        creation = require_mapping(rule.get("创建"), "宗门.创建")
        self._space_name_suffix = _require_text(creation.get("空间名称后缀"))
        follow = require_mapping(
            self._data.dataset("宗门同行规则").get("同行"), "同行.json"
        )
        invitation = require_mapping(rule.get("邀请"), "宗门.邀请")
        roles = require_mapping(rule.get("身份"), "宗门.身份")
        self._name_min = positive_int(name.get("最短长度"), "宗门.名称.最短长度")
        self._name_max = positive_int(name.get("最长长度"), "宗门.名称.最长长度")
        self._name_pattern = _require_text(name.get("匹配"))
        self._follow_guard_rule = _require_text(follow.get("状态守卫"))
        self._player_state.validate_guard_rule(self._follow_guard_rule)
        self._maximum_followers = positive_int(
            follow.get("成员上限"), "宗门.同行.成员上限"
        )
        self._invitation_seconds = positive_int(
            invitation.get("有效秒数"), "宗门.邀请.有效秒数"
        )
        self._guard_rule = _require_text(creation.get("状态守卫"))
        self._leader_role = _require_text(roles.get("宗主"))
        self._elder_role = _require_text(roles.get("长老"))
        self._disciple_role = _require_text(roles.get("弟子"))
        if roles.get("新入宗门") != self._disciple_role:
            raise JsonDataError("新入宗门成员必须是弟子")
        if roles.get("宗主转让后") != self._elder_role:
            raise JsonDataError("宗主转让后必须成为长老")
        if len({self._leader_role, self._elder_role, self._disciple_role}) != 3:
            raise JsonDataError("宗主,长老和弟子身份必须互不相同")
        self._officer_roles = frozenset({self._leader_role, self._elder_role})
        if not self._location.status().initialized:
            raise RuntimeError("位置核心必须先于宗门核心启动")
        self._initialized = True
        return self.status()

    def status(self) -> SectServiceStatus:
        return SectServiceStatus(
            self._initialized,
            self._maximum_followers,
            self._invitation_seconds,
        )

    async def membership(self, game_user_id: str) -> SectMember | None:
        self._require_initialized()
        record = await self._database.get_shared_member(
            ENTITY_TYPE, _require_text(game_user_id)
        )
        if record is None:
            return None
        return SectMember(
            record.entity_id,
            record.game_user_id,
            record.role,
            record.join_order,
            record.version,
        )

    def is_leader(self, role: str) -> bool:
        self._require_initialized()
        return role == self._leader_role

    def is_officer(self, role: str) -> bool:
        self._require_initialized()
        return role in self._officer_roles

    async def sect(self, sect_id: str) -> SectSnapshot | None:
        self._require_initialized()
        record = await self._database.get_shared_entity(
            ENTITY_TYPE, _require_text(sect_id)
        )
        if record is None:
            return None
        value = record.value
        anchor = value.get("开辟坐标")
        if not isinstance(anchor, (list, tuple)) or len(anchor) != 2:
            raise SectError("sect_snapshot_invalid")
        sect_name = _require_text(value.get("名称"))
        space_name = str(
            value.get("空间名称") or f"{sect_name }{self ._space_name_suffix }"
        )
        return SectSnapshot(
            record.entity_id,
            sect_name,
            _require_text(value.get("宗主")),
            _require_text(value.get("空间编号")),
            space_name,
            (int(anchor[0]), int(anchor[1])),
            record.version,
        )

    async def member_space_name(self, game_user_id: str, space_id: str) -> str:
        """仅返回与玩家当前位置匹配的所属宗门空间名称。"""
        if not space_id:
            return ""
        member = await self.membership(game_user_id)
        sect = await self.sect(member.sect_id) if member is not None else None
        return sect.space_name if sect is not None and sect.space_id == space_id else ""

    async def membership_many(
        self, user_ids: tuple[str, ...]
    ) -> tuple[SectMember | None, ...]:
        """批量取一批人的宗门籍，语义与逐个 `membership` 等价。

        一次读完；没有登记的人在该位置返回 `None`（与逐个 `membership` 的 None 同义），
        返回值顺序与输入一致。
        """

        self._require_initialized()
        normalized = tuple(_require_text(value) for value in user_ids)
        unique = tuple(dict.fromkeys(normalized))
        if not unique:
            return ()
        rows = await self._database.get_shared_members(ENTITY_TYPE, unique)
        by_user = {row.game_user_id: row for row in rows}
        return tuple(
            (
                SectMember(
                    row.entity_id,
                    row.game_user_id,
                    row.role,
                    row.join_order,
                    row.version,
                )
                if (row := by_user.get(game_user_id)) is not None
                else None
            )
            for game_user_id in normalized
        )

    async def members(self, sect_id: str) -> tuple[SectMember, ...]:
        rows = await self._database.list_shared_members(
            ENTITY_TYPE, _require_text(sect_id)
        )
        return tuple(
            SectMember(
                row.entity_id, row.game_user_id, row.role, row.join_order, row.version
            )
            for row in rows
        )

    async def follow(self, sect_id: str) -> SectFollowSnapshot | None:
        self._require_initialized()
        record = await self._database.get_shared_entity(
            FOLLOW_ENTITY_TYPE, _require_text(sect_id)
        )
        if record is None:
            return None
        value = record.value
        members = value.get("成员")
        if (
            not isinstance(members, Sequence)
            or isinstance(members, (str, bytes))
            or not members
        ):
            raise SectError("sect_follow_invalid")
        return SectFollowSnapshot(
            record.entity_id,
            _require_text(value.get("宗主")),
            tuple(_require_text(item) for item in members),
            record.version,
        )

    async def follow_membership(self, game_user_id: str) -> SectFollowMembership | None:
        self._require_initialized()
        record = await self._database.get_shared_member(
            FOLLOW_ENTITY_TYPE, _require_text(game_user_id)
        )
        if record is None:
            return None
        group = await self.follow(record.entity_id)
        if group is None or record.game_user_id not in group.member_user_ids:
            raise SectError("sect_follow_incomplete")
        return SectFollowMembership(
            group.sect_id,
            record.game_user_id,
            group.leader_user_id,
            group.member_user_ids,
        )

    async def plan_follow_membership_guards(
        self, user_ids: tuple[str, ...],
    ) -> tuple[SharedMemberMutation, ...]:
        """批量绑定宗门同行归属；未加入也作为必须核验的事实。"""
        self._require_initialized()
        users = tuple(dict.fromkeys(_require_text(user) for user in user_ids))
        records = {row.game_user_id: row for row in
                   await self._database.get_shared_members(FOLLOW_ENTITY_TYPE, users)}
        return tuple(SharedMemberMutation(
            FOLLOW_ENTITY_TYPE, user, row.entity_id if row else None,
            row.role if row else "", row.join_order if row else 0,
            row.version if row else 0, check_only=True,
        ) for user in users for row in (records.get(user),))

    async def public_follow_many(
        self, user_ids: tuple[str, ...]
    ) -> tuple[PublicSectFollowState, ...]:
        records = await self._database.get_shared_members(FOLLOW_ENTITY_TYPE, user_ids)
        by_user = {record.game_user_id: record for record in records}
        groups = {
            sect_id: await self.follow(sect_id)
            for sect_id in dict.fromkeys(record.entity_id for record in records)
        }
        return tuple(
            PublicSectFollowState(
                game_user_id,
                (record := by_user.get(game_user_id)) is not None
                and groups.get(record.entity_id) is not None,
                record is not None
                and (group := groups.get(record.entity_id)) is not None
                and group.leader_user_id == game_user_id,
                (
                    len(group.member_user_ids)
                    if record is not None and group is not None
                    else 0
                ),
            )
            for game_user_id in user_ids
        )

    async def plan_follow_guard(self, sect_id: str) -> SharedEntityMutation:
        """冻结当前宗门同行名单供跨领域事务核验，不写回。"""
        record = await self._database.get_shared_entity(FOLLOW_ENTITY_TYPE, sect_id)
        if record is None:
            raise SectChanged()
        return SharedEntityMutation(FOLLOW_ENTITY_TYPE, sect_id, record.value,
                                    record.version, check_only=True)

    @_replayable
    async def assemble(self, game_user_id: str, request_id: str) -> SectFollowSnapshot:
        """宗主开启本次同行；不逐人写邀请，成员通过加入主动进入。"""
        member = await self._require_member(game_user_id)
        if member.role != self._leader_role:
            raise NotLeader()
        existing = await self.follow(member.sect_id)
        if existing is not None:
            if existing.leader_user_id != member.game_user_id:
                raise SectChanged()
            return existing
        value = {
            "名称": f"宗门同行-{member .sect_id }",
            "宗门编号": member.sect_id,
            "宗主": member.game_user_id,
            "成员": [member.game_user_id],
            "成员数量": 1,
        }
        try:
            await self._commit(
                TransactionCommand(
                    member.game_user_id,
                    _require_text(request_id),
                    "召集宗门同行",
                    (
                        SharedEntityMutation(
                            FOLLOW_ENTITY_TYPE, member.sect_id, value, 0
                        ),
                        SharedMemberMutation(
                            FOLLOW_ENTITY_TYPE,
                            member.game_user_id,
                            member.sect_id,
                            self._leader_role,
                            1,
                            0,
                        ),
                    ),
                    {"宗门编号": member.sect_id},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()
        return SectFollowSnapshot(
            member.sect_id, member.game_user_id, (member.game_user_id,), 1
        )

    @_replayable
    async def join_follow(
        self, game_user_id: str, request_id: str
    ) -> SectFollowSnapshot:
        member = await self._require_member(game_user_id)
        if member.role == self._leader_role:
            return await self.assemble(game_user_id, request_id)
        current = await self.follow_membership(game_user_id)
        if current is not None:
            group = await self.follow(current.sect_id)
            if group is None:
                raise SectChanged()
            return group
        group = await self.follow(member.sect_id)
        if group is None:
            raise SectConflictError("follow_not_started")
        if len(group.member_user_ids) >= self._maximum_followers:
            raise SectConflictError("follow_full")
        members = group.member_user_ids + (game_user_id,)
        value = _follow_value(group, members)
        try:
            await self._commit(
                TransactionCommand(
                    game_user_id,
                    _require_text(request_id),
                    "加入宗门同行",
                    (
                        SharedEntityMutation(
                            FOLLOW_ENTITY_TYPE, group.sect_id, value, group.version
                        ),
                        SharedMemberMutation(
                            FOLLOW_ENTITY_TYPE,
                            game_user_id,
                            group.sect_id,
                            "成员",
                            len(members),
                            0,
                        ),
                    ),
                    {"宗门编号": group.sect_id},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()
        return SectFollowSnapshot(
            group.sect_id, group.leader_user_id, members, group.version + 1
        )

    @_replayable
    async def leave_follow(self, game_user_id: str, request_id: str) -> None:
        membership = await self.follow_membership(game_user_id)
        if membership is None:
            raise SectConflictError("not_following")
        if membership.leader_user_id == game_user_id:
            raise SectConflictError("follow_leader_cannot_leave")
        await self._remove_follow_member(
            game_user_id, membership, game_user_id, request_id, "退出宗门同行"
        )

    @_replayable
    async def kick_follow(
        self, game_user_id: str, target_user_id: str, request_id: str
    ) -> None:
        actor = await self._require_member(game_user_id)
        if actor.role != self._leader_role:
            raise NotLeader()
        target = await self.follow_membership(target_user_id)
        if target is None or target.sect_id != actor.sect_id:
            raise SectConflictError("target_not_following")
        if target.game_user_id == target.leader_user_id:
            raise CannotRemoveLeader()
        await self._remove_follow_member(
            game_user_id, target, target.game_user_id, request_id, "请离宗门同行"
        )

    @_replayable
    async def disband_follow(self, game_user_id: str, request_id: str) -> None:
        actor = await self._require_member(game_user_id)
        if actor.role != self._leader_role:
            raise NotLeader()
        group = await self.follow(actor.sect_id)
        if group is None:
            raise SectConflictError("not_following")
        operations: list[object] = [
            SharedEntityMutation(FOLLOW_ENTITY_TYPE, group.sect_id, None, group.version)
        ]
        for member_id in group.member_user_ids:
            record = await self._database.get_shared_member(
                FOLLOW_ENTITY_TYPE, member_id
            )
            if record is not None:
                operations.append(
                    SharedMemberMutation(
                        FOLLOW_ENTITY_TYPE, member_id, None, "", 1, record.version
                    )
                )
        try:
            await self._commit(
                TransactionCommand(
                    game_user_id,
                    _require_text(request_id),
                    "解散宗门同行",
                    tuple(operations),
                    {"宗门编号": group.sect_id},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()

    async def _remove_follow_member(
        self,
        actor_user_id: str,
        membership: SectFollowMembership,
        target: str,
        request_id: str,
        business_type: str,
    ) -> None:
        group = await self.follow(membership.sect_id)
        record = await self._database.get_shared_member(FOLLOW_ENTITY_TYPE, target)
        if group is None or record is None:
            raise SectChanged()
        members = tuple(value for value in group.member_user_ids if value != target)
        operations: list[object] = [
            SharedEntityMutation(
                FOLLOW_ENTITY_TYPE,
                group.sect_id,
                _follow_value(group, members),
                group.version,
            ),
            SharedMemberMutation(
                FOLLOW_ENTITY_TYPE, target, None, "", 1, record.version
            ),
        ]
        try:
            await self._commit(
                TransactionCommand(
                    actor_user_id,
                    _require_text(request_id),
                    business_type,
                    tuple(operations),
                    {"宗门编号": group.sect_id, "目标": target},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()

    async def plan_space_access(self, leader: str, participants: tuple[str, ...]):
        member = await self._require_member(leader)
        sect = await self.sect(member.sect_id)
        if sect is None:
            raise SectChanged()
        record = await self._database.get_shared_entity(ENTITY_TYPE, sect.sect_id)
        if record is None or record.version != sect.version:
            raise SectChanged()
        operations = [SharedEntityMutation(ENTITY_TYPE, sect.sect_id, record.value, record.version)]
        admitted, rejected = [], []
        for game_user_id in participants:
            record = await self._database.get_shared_member(ENTITY_TYPE, game_user_id)
            if record is not None:
                operations.append(SharedMemberMutation(ENTITY_TYPE, game_user_id, record.entity_id, record.role, record.join_order, record.version))
            (admitted if record is not None and record.entity_id == sect.sect_id else rejected).append(game_user_id)
        return sect, tuple(admitted), tuple(rejected), tuple(operations)

    async def committed_operation(self, user: str, request: str, intent, *, inferred_anchor: bool = False):
        committed = await self._database.committed_transaction(user, request)
        if committed is None:
            return None
        stored = materialize(committed.payload.get("请求"))
        if inferred_anchor and isinstance(stored, dict) and intent["操作"] == "create":
            intent = {"操作": "create", "参数": {**intent["参数"], "anchor_xy": stored["参数"]["anchor_xy"]}}
        if stored != intent:
            raise SectChanged()
        return committed.payload

    @staticmethod
    def _operation_result(payload):
        operation = payload["请求"]["操作"]
        if operation == "invite":
            value = payload["邀请结果"]
            return SectInvitation(value["宗门编号"], value["宗门名称"], value["邀请者"],
                value["目标"], _time(value["到期时间"]), value["版本"], False)
        if operation in {"create", "accept", "transfer"}:
            value = payload["宗门结果"]
            return SectSnapshot(value["编号"], value["名称"], value["宗主"],
                value["空间编号"], value["空间名称"], tuple(value["开辟坐标"]), value["版本"])
        if operation in {"assemble", "join_follow"}:
            value = payload["同行结果"]
            return SectFollowSnapshot(value["宗门编号"], value["宗主"], tuple(value["成员"]), value["版本"])
        if operation in {"appoint_elder", "remove_elder"}:
            value = payload["成员结果"]
            return SectMember(value["宗门编号"], value["目标"], value["身份"], value["顺序"], value["版本"])
        return None

    async def _commit(self, command: TransactionCommand):
        """宗门身份及同行名单变更与受影响成员准入在同一事务中核验。"""
        active = _REQUEST_INTENT.get()
        payload = dict(command.payload)
        if active is not None:
            if active[:3] != (id(self), command.game_user_id, command.request_id):
                raise SectChanged()
            payload["请求"] = active[3]
        for operation in command.operations:
            if isinstance(operation, SharedEntityMutation) and operation.value is not None:
                if operation.entity_type == ENTITY_TYPE:
                    payload["宗门结果"] = {**operation.value, "编号": operation.entity_id,
                                           "版本": operation.expected_version + 1}
                elif operation.entity_type == FOLLOW_ENTITY_TYPE:
                    payload["同行结果"] = {**operation.value, "宗门编号": operation.entity_id,
                                           "版本": operation.expected_version + 1}
            elif isinstance(operation, StateMutation) and operation.state_type == INVITATION_STATE and operation.value is not None:
                payload["邀请结果"] = {**operation.value, "版本": operation.expected_version + 1}
            elif isinstance(operation, SharedMemberMutation) and operation.entity_type == ENTITY_TYPE and command.business_type in {"任命长老", "罢免长老"}:
                payload["成员结果"] = {"宗门编号": operation.entity_id, "目标": operation.game_user_id,
                    "身份": operation.role, "顺序": operation.join_order, "版本": operation.expected_version + 1}
        command = replace(command, payload=payload)
        users = []
        for operation in command.operations:
            if isinstance(operation, SharedMemberMutation) and operation.entity_type == ENTITY_TYPE and not operation.check_only:
                users.append(operation.game_user_id)
            elif isinstance(operation, StateMutation) and operation.state_type == INVITATION_STATE and operation.value is not None:
                users.append(operation.game_user_id)
            if isinstance(operation, SharedEntityMutation) and operation.entity_type == FOLLOW_ENTITY_TYPE:
                current = await self.follow(operation.entity_id)
                if current is not None:
                    users.extend(current.member_user_ids)
                if operation.value is not None:
                    users.extend(_require_text(item) for item in operation.value["成员"])
        guarded = list(command.operations)
        # 操作权限与身份写入同笔核验，防止检查后转让、降职或离宗仍能执掌。
        authority = {
            "宗门邀请": self._officer_roles,
            "逐出宗门": self._officer_roles,
            "转让宗主": (self._leader_role,),
            "任命长老": (self._leader_role,),
            "罢免长老": (self._leader_role,),
            "解散宗门": (self._leader_role,),
        }
        allowed_roles = authority.get(command.business_type)
        if allowed_roles is not None:
            actor = await self.membership(command.game_user_id)
            if actor is None or actor.role not in allowed_roles:
                if command.business_type in {"宗门邀请", "逐出宗门"}:
                    raise NotOfficer()
                raise NotLeader()
            if command.payload.get("宗门编号") != actor.sect_id:
                raise SectChanged()
            existing = next((row for row in guarded if isinstance(row, SharedMemberMutation)
                             and row.entity_type == ENTITY_TYPE and row.game_user_id == actor.game_user_id), None)
            if existing is None:
                guarded.append(SharedMemberMutation(ENTITY_TYPE, actor.game_user_id, actor.sect_id,
                    actor.role, actor.join_order, actor.version, check_only=True))
            elif existing.expected_version != actor.version:
                raise SectChanged()
        deleted_spaces = set()
        for operation in command.operations:
            if isinstance(operation, SharedEntityMutation) and operation.entity_type == ENTITY_TYPE and operation.value is None:
                sect = await self.sect(operation.entity_id)
                if sect is not None:
                    deleted_spaces.add(sect.space_id)
                    guarded.extend(await self._location.plan_evict_space(sect.space_id))
        for operation in command.operations:
            if isinstance(operation, SharedMemberMutation) and operation.entity_type == ENTITY_TYPE and operation.entity_id is None:
                member = await self.membership(operation.game_user_id)
                sect = await self.sect(member.sect_id) if member is not None else None
                if sect is not None and sect.space_id not in deleted_spaces:
                    guarded.extend(await self._location.plan_evict_space(sect.space_id, (operation.game_user_id,)))
        for user in dict.fromkeys(users):
            try:
                checks = await self._player_state.plan_guard(user, self._follow_guard_rule)
            except PlayerStateConflictError as exc:
                raise ActorBusy()
            for check in checks:
                matching = next((item for item in guarded if isinstance(item, StateMutation)
                                 and (item.game_user_id, item.state_type, item.state_key)
                                 == (check.game_user_id, check.state_type, check.state_key)), None)
                if matching is None:
                    guarded.append(check)
                elif matching.expected_version != check.expected_version:
                    raise StateConflictError("同行成员状态版本已变化")
        return await self._database.commit(TransactionCommand(
            command.game_user_id, command.request_id, command.business_type,
            tuple(guarded), command.payload))

    async def pending_invitation(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> SectInvitation | None:
        snapshot = await self._database.get(
            StateAddress(_require_text(game_user_id), INVITATION_STATE, MAIN_KEY)
        )
        if snapshot is None:
            return None
        value = snapshot.value
        expires_at = _time(value.get("到期时间"))
        current = utc(now, naive="assume")
        return SectInvitation(
            _require_text(value.get("宗门编号")),
            _require_text(value.get("宗门名称")),
            _require_text(value.get("邀请者")),
            _require_text(value.get("目标")),
            expires_at,
            snapshot.version,
            current >= expires_at,
        )

    @_replayable
    async def create(
        self, game_user_id: str, request_id: str, name: str, anchor_xy: tuple[int, int]
    ) -> SectSnapshot:
        self._require_initialized()
        user = _require_text(game_user_id)
        request = _require_text(request_id)
        normalized_name = self._validate_name(name)
        guard = await self._player_state.authorize(user, self._guard_rule)
        if not guard.allowed:
            raise ActorBusy()
        if await self.membership(user) is not None:
            raise AlreadyMember()
        if (
            await self._database.get_shared_entity_by_name(ENTITY_TYPE, normalized_name)
            is not None
        ):
            raise NameOccupied()
        sect_id = _id("sect", user, request)
        space_id = sect_id
        space_name = f"{normalized_name }{self ._space_name_suffix }"
        value = {
            "编号": sect_id,
            "名称": normalized_name,
            "宗主": user,
            "空间编号": space_id,
            "空间名称": space_name,
            "开辟坐标": list(anchor_xy),
            "成员数量": 1,
        }
        try:
            await self._commit(
                TransactionCommand(
                    user,
                    request,
                    "创建宗门",
                    (
                        SharedEntityMutation(ENTITY_TYPE, sect_id, value, 0),
                        SharedMemberMutation(
                            ENTITY_TYPE, user, sect_id, self._leader_role, 1, 0
                        ),
                    ),
                    {"宗门编号": sect_id, "名称": normalized_name},
                )
            )
        except SharedConstraintError as exc:
            raise NameOccupied()
        except (StateConflictError, IdempotencyConflictError) as exc:
            raise SectChanged()
        return SectSnapshot(
            sect_id, normalized_name, user, space_id, space_name, anchor_xy, 1
        )

    @_replayable
    async def invite(
        self, inviter: str, target: str, request_id: str, *, now: datetime | None = None
    ) -> SectInvitation:
        self._require_initialized()
        inviter = _require_text(inviter)
        target = _require_text(target)
        if inviter == target:
            raise CannotInviteSelf()
        own = await self.membership(inviter)
        if own is None:
            raise NotMember()
        if own.role not in self._officer_roles:
            raise NotOfficer()
        if await self.membership(target) is not None:
            raise TargetAlreadyMember()
        existing = await self._database.get(
            StateAddress(target, INVITATION_STATE, MAIN_KEY)
        )
        current = utc(now, naive="assume")
        if existing is not None:
            pending = await self.pending_invitation(target, now=current)
            if pending is not None and not pending.expired:
                raise PendingInvitationExists()
        sect = await self.sect(own.sect_id)
        if sect is None:
            raise SectChanged()
        expires = current + timedelta(seconds=self._invitation_seconds)
        value = {
            "宗门编号": sect.sect_id,
            "宗门名称": sect.name,
            "邀请者": inviter,
            "目标": target,
            "到期时间": expires.isoformat(),
        }
        try:
            await self._commit(
                TransactionCommand(
                    inviter,
                    _require_text(request_id),
                    "宗门邀请",
                    (
                        StateMutation(
                            target,
                            INVITATION_STATE,
                            MAIN_KEY,
                            value,
                            existing.version if existing else 0,
                        ),
                    ),
                    {"宗门编号": sect.sect_id, "目标": target},
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            raise SectChanged()
        return SectInvitation(
            sect.sect_id,
            sect.name,
            inviter,
            target,
            expires,
            (existing.version if existing else 0) + 1,
            False,
        )

    @_replayable
    async def accept(
        self, game_user_id: str, request_id: str, *, now: datetime | None = None
    ) -> SectSnapshot:
        target = _require_text(game_user_id)
        invitation = await self.pending_invitation(target, now=now)
        if invitation is None:
            raise InvitationMissing()
        if invitation.expired:
            raise InvitationExpired()
        sect = await self.sect(invitation.sect_id)
        if sect is None:
            raise InvitationExpired()
        if await self.membership(target) is not None:
            raise AlreadyMember()
        members = await self.members(sect.sect_id)
        value = _sect_value(sect, member_count=len(members) + 1)
        try:
            await self._commit(
                TransactionCommand(
                    target,
                    _require_text(request_id),
                    "接受宗门邀请",
                    (
                        SharedEntityMutation(
                            ENTITY_TYPE, sect.sect_id, value, sect.version
                        ),
                        SharedMemberMutation(
                            ENTITY_TYPE,
                            target,
                            sect.sect_id,
                            self._disciple_role,
                            len(members) + 1,
                            0,
                        ),
                        StateMutation(
                            target, INVITATION_STATE, MAIN_KEY, None, invitation.version
                        ),
                    ),
                    {"宗门编号": sect.sect_id, "邀请者": invitation.inviter_user_id},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()
        return sect

    @_replayable
    async def reject(self, game_user_id: str, request_id: str) -> None:
        target = _require_text(game_user_id)
        invitation = await self.pending_invitation(target)
        if invitation is None:
            raise InvitationMissing()
        try:
            await self._commit(
                TransactionCommand(
                    target,
                    _require_text(request_id),
                    "拒绝宗门邀请",
                    (
                        StateMutation(
                            target, INVITATION_STATE, MAIN_KEY, None, invitation.version
                        ),
                    ),
                    {"宗门编号": invitation.sect_id, "邀请者": invitation.inviter_user_id},
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            raise SectChanged()

    @_replayable
    async def leave(
        self, game_user_id: str, request_id: str, *, operations: Sequence[StateMutation] = ()
    ) -> None:
        member = await self._require_member(game_user_id)
        if member.role == self._leader_role:
            raise LeaderCannotLeave()
        await self._commit_member_delete(member, request_id, "退出宗门", operations)

    @_replayable
    async def kick(
        self, game_user_id: str, target: str, request_id: str, *, operations: Sequence[StateMutation] = ()
    ) -> None:
        actor = await self._require_member(game_user_id)
        if actor.role not in self._officer_roles:
            raise NotOfficer()
        member = await self.membership(target)
        if member is None or member.sect_id != actor.sect_id:
            raise TargetNotMember()
        if member.role == self._leader_role:
            raise CannotRemoveLeader()
        if member.role == self._elder_role:
            raise ElderMustBeRemovedFirst()
        await self._commit_member_delete(member, request_id, "逐出宗门", operations, actor_user_id=game_user_id)

    @_replayable
    async def appoint_elder(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectMember:
        actor = await self._require_member(game_user_id)
        if actor.role != self._leader_role:
            raise NotLeader()
        member = await self.membership(target)
        if member is None or member.sect_id != actor.sect_id:
            raise TargetNotMember()
        if member.role != self._disciple_role:
            raise TargetNotDisciple()
        return await self._change_role(
            actor, member, self._elder_role, request_id, "任命长老"
        )

    @_replayable
    async def remove_elder(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectMember:
        actor = await self._require_member(game_user_id)
        if actor.role != self._leader_role:
            raise NotLeader()
        member = await self.membership(target)
        if member is None or member.sect_id != actor.sect_id:
            raise TargetNotMember()
        if member.role != self._elder_role:
            raise TargetNotElder()
        return await self._change_role(
            actor, member, self._disciple_role, request_id, "罢免长老"
        )

    @_replayable
    async def transfer(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectSnapshot:
        actor = await self._require_member(game_user_id)
        if actor.role != self._leader_role:
            raise NotLeader()
        if actor.game_user_id == target:
            raise CannotTransferSelf()
        member = await self.membership(target)
        if member is None or member.sect_id != actor.sect_id:
            raise TargetNotMember()
        sect_record = await self._database.get_shared_entity(ENTITY_TYPE, actor.sect_id)
        if sect_record is None:
            raise SectChanged()
        value = dict(sect_record.value)
        value["宗主"] = target
        operations = [
            SharedEntityMutation(
                ENTITY_TYPE, actor.sect_id, value, sect_record.version
            ),
            SharedMemberMutation(
                ENTITY_TYPE,
                actor.game_user_id,
                actor.sect_id,
                self._elder_role,
                actor.join_order,
                actor.version,
            ),
            SharedMemberMutation(
                ENTITY_TYPE,
                target,
                actor.sect_id,
                self._leader_role,
                member.join_order,
                member.version,
            ),
        ]
        operations.extend(await self._follow_delete_operations(actor.sect_id))
        try:
            await self._commit(
                TransactionCommand(
                    actor.game_user_id,
                    _require_text(request_id),
                    "转让宗主",
                    tuple(operations),
                    {"宗门编号": actor.sect_id, "新宗主": target},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()
        return SectSnapshot(
            sect_record.entity_id,
            _require_text(value.get("名称")),
            target,
            _require_text(value.get("空间编号")),
            str(
                value.get("空间名称")
                or f"{_require_text (value .get ('名称'))}{self ._space_name_suffix }"
            ),
            (int(value["开辟坐标"][0]), int(value["开辟坐标"][1])),
            sect_record.version + 1,
        )

    async def _change_role(
        self,
        actor: SectMember,
        member: SectMember,
        role: str,
        request_id: str,
        business_type: str,
    ) -> SectMember:
        try:
            receipt = await self._commit(
                TransactionCommand(
                    actor.game_user_id,
                    _require_text(request_id),
                    business_type,
                    (
                        SharedMemberMutation(
                            ENTITY_TYPE,
                            member.game_user_id,
                            member.sect_id,
                            role,
                            member.join_order,
                            member.version,
                        ),
                    ),
                    {
                        "宗门编号": member.sect_id,
                        "目标": member.game_user_id,
                        "身份": role,
                    },
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()
        return SectMember(
            member.sect_id,
            member.game_user_id,
            role,
            member.join_order,
            member.version + (0 if receipt.replayed else 1),
        )

    @_replayable
    async def disband(
        self, game_user_id: str, request_id: str, *, operations: Sequence[StateMutation] = (),
        expected_version: int | None = None,
    ) -> None:
        member = await self._require_member(game_user_id)
        if member.role != self._leader_role:
            raise NotLeader()
        vault_guards = []
        for entity_type in ("宗门万珍殿",):
            storage = await self._database.get_shared_entity(
                entity_type, member.sect_id
            )
            if storage is not None and (
                int(storage.value.get("灵石") or 0) > 0
                or bool(storage.value.get("条目"))
            ):
                raise StorageNotEmpty()
            vault_guards.append(SharedEntityMutation(
                entity_type, member.sect_id, None,
                storage.version if storage is not None else 0,
                check_only=storage is None,
            ))
        sect_record = await self._database.get_shared_entity(
            ENTITY_TYPE, member.sect_id
        )
        if sect_record is None:
            raise SectChanged()
        if expected_version is not None and sect_record.version != expected_version:
            raise SectChanged()
        members = await self.members(member.sect_id)
        operations = [*operations, *vault_guards] + [
            SharedEntityMutation(
                ENTITY_TYPE, member.sect_id, None, sect_record.version
            ),
        ] + [
            SharedMemberMutation(
                ENTITY_TYPE, value.game_user_id, None, "", 1, value.version
            )
            for value in members
        ]
        for entity_type in ("宗门灵脉", "宗门灵田"):
            production = await self._database.get_shared_entity(
                entity_type, member.sect_id
            )
            if production is not None:
                operations.append(
                    SharedEntityMutation(
                        entity_type, member.sect_id, None, production.version
                    )
                )
        operations.extend(await self._follow_delete_operations(member.sect_id))
        try:
            await self._commit(
                TransactionCommand(
                    member.game_user_id,
                    _require_text(request_id),
                    "解散宗门",
                    tuple(operations),
                    {"宗门编号": member.sect_id},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()

    async def _commit_member_delete(
        self, member: SectMember, request_id: str, business_type: str,
        extra_operations: Sequence[StateMutation] = (), *, actor_user_id: str | None = None,
    ) -> None:
        sect = await self.sect(member.sect_id)
        if sect is None:
            raise SectChanged()
        members = await self.members(member.sect_id)
        value = _sect_value(sect, member_count=len(members) - 1)
        operations = list(extra_operations) + [
            SharedEntityMutation(ENTITY_TYPE, member.sect_id, value, sect.version),
            SharedMemberMutation(
                ENTITY_TYPE,
                member.game_user_id,
                None,
                "",
                1,
                member.version,
            ),
        ]
        follow = await self.follow_membership(member.game_user_id)
        if follow is not None:
            group = await self.follow(follow.sect_id)
            record = await self._database.get_shared_member(
                FOLLOW_ENTITY_TYPE, member.game_user_id
            )
            if group is None or record is None:
                raise SectChanged()
            remaining = tuple(
                value for value in group.member_user_ids if value != member.game_user_id
            )
            operations.extend(
                (
                    SharedEntityMutation(
                        FOLLOW_ENTITY_TYPE,
                        group.sect_id,
                        _follow_value(group, remaining),
                        group.version,
                    ),
                    SharedMemberMutation(
                        FOLLOW_ENTITY_TYPE,
                        member.game_user_id,
                        None,
                        "",
                        1,
                        record.version,
                    ),
                )
            )
        try:
            await self._commit(
                TransactionCommand(
                    actor_user_id or member.game_user_id,
                    _require_text(request_id),
                    business_type,
                    tuple(operations),
                    {"宗门编号": member.sect_id, "目标": member.game_user_id},
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectChanged()

    async def _follow_delete_operations(
        self, sect_id: str
    ) -> list[SharedEntityMutation | SharedMemberMutation]:
        group = await self.follow(sect_id)
        if group is None:
            return []
        operations: list[SharedEntityMutation | SharedMemberMutation] = [
            SharedEntityMutation(FOLLOW_ENTITY_TYPE, sect_id, None, group.version)
        ]
        for game_user_id in group.member_user_ids:
            record = await self._database.get_shared_member(
                FOLLOW_ENTITY_TYPE, game_user_id
            )
            if record is None:
                raise SectChanged()
            operations.append(
                SharedMemberMutation(
                    FOLLOW_ENTITY_TYPE, game_user_id, None, "", 1, record.version
                )
            )
        return operations

    async def _require_member(self, game_user_id: str) -> SectMember:
        member = await self.membership(_require_text(game_user_id))
        if member is None:
            raise NotMember()
        return member

    def _validate_name(self, name: str) -> str:
        import re

        if (
            not isinstance(name, str)
            or not name.strip()
            or not self._name_min <= len(name) <= self._name_max
            or name != name.strip()
            or re.fullmatch(self._name_pattern, name) is None
        ):
            raise NameInvalid(self._name_min, self._name_max)
        return name

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("宗门核心微服务尚未初始化")


def _require_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise SectError("invalid_text")
    return value


def _time(value: object) -> datetime:
    try:
        return utc(datetime.fromisoformat(str(value)), naive="assume")
    except ValueError as exc:
        raise SectError("invitation_time_invalid") from exc


def _id(prefix: str, *parts: str) -> str:
    return f"{prefix }-{uuid5 (NAMESPACE_URL ,'\\0'.join (parts )).hex [:20 ]}"


def _sect_value(sect: SectSnapshot, *, member_count: int) -> dict[str, object]:
    return {
        "编号": sect.sect_id,
        "名称": sect.name,
        "宗主": sect.leader_user_id,
        "空间编号": sect.space_id,
        "空间名称": sect.space_name,
        "开辟坐标": list(sect.anchor_xy),
        "成员数量": member_count,
    }


def _follow_value(
    group: SectFollowSnapshot, members: tuple[str, ...]
) -> dict[str, object]:
    return {
        "名称": f"宗门同行-{group .sect_id }",
        "宗门编号": group.sect_id,
        "宗主": group.leader_user_id,
        "成员": list(members),
        "成员数量": len(members),
    }


__all__ = [
    "ENTITY_TYPE",
    "FOLLOW_ENTITY_TYPE",
    "INVITATION_STATE",
    "MAIN_KEY",
    "SectService",
]
