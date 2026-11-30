"""托管计划核心：持久化自定义循环并为本地驱动器生成单步命令。"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import (
    SharedEntityRecord,
    DatabaseService,
    SharedEntityMutation,
    StateAddress,
    StateConflictError,
    IdempotencyConflictError,
    StateMutation,
    TransactionCommand,
)

import asyncio
import hashlib
from dataclasses import replace
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from types import MappingProxyType

from plugins.xiuxian.game.core.action_group import ActionGroup, ActionGroupError, ActionGroupService
from plugins.xiuxian.game.core.activity_shared import parse_time, utc
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    materialize,
    nonempty_text,
    nonnegative_int,
    positive_int,
)
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateConflictError, StateTransitionCommand

from .contracts import (
    HostingActivity,
    HostingError,
    HostingExecution,
    HostingServiceStatus,
    HostingSession,
)

CONTROL_TYPE = "控制"
PLAN_ENTITY_TYPE = "托管计划"
LATEST_STATE = "hosting_latest"
LATEST_KEY = "main"
RUNNING = "运行中"
PAUSED = "已暂停"
WAIT_START = "待开始"
WAIT_END = "待结束"
EXECUTE_START = "执行开始"
EXECUTE_END = "执行结束"
PHASES = frozenset({WAIT_START, WAIT_END, EXECUTE_START, EXECUTE_END})


class HostingService:

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        player_state: PlayerStateService,
        action_group: ActionGroupService,
    ) -> None:
        self._data = data
        self._database = database
        self._player_state = player_state
        self._action_group = action_group
        self._initialized = False
        self._control_states: Mapping[str, str] = MappingProxyType({})
        self._mode_names: Mapping[str, str] = MappingProxyType({})
        self._role_names: Mapping[str, str] = MappingProxyType({})
        self._activities: Mapping[str, HostingActivity] = MappingProxyType({})
        self._context_fields = frozenset()
        self._activity_seconds = 0
        self._maximum_seconds = 0
        self._minimum_activities = 0
        self._maximum_activities = 0
        self._maximum_batch_units = 0

    def initialize(self) -> HostingServiceStatus:
        if self._initialized:
            raise RuntimeError("托管核心微服务已经初始化")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于托管核心启动")
        if not self._player_state.status().initialized:
            raise RuntimeError("玩家状态核心必须先于托管核心启动")
        if not self._action_group.status().initialized:
            raise RuntimeError("行动编排核心必须先于托管核心启动")

        rule = require_mapping(self._data.dataset("托管规则").get("托管"), "托管.json")
        control_states = _string_mapping(rule.get("控制状态"), "托管.控制状态")
        mode_names = _string_mapping(rule.get("同行类型"), "托管.同行类型")
        role_names = _string_mapping(rule.get("托管身份"), "托管.托管身份")
        context_fields = frozenset(_strings(rule.get("上下文字段"), "托管.上下文字段"))
        activity_seconds = positive_int(rule.get("活动时长秒数"), "托管.活动时长秒数")
        maximum_batch_units = positive_int(
            rule.get("每批最多单位数"), "托管.每批最多单位数"
        )
        maximum_seconds = positive_int(
            rule.get("单次托管最长秒数"), "托管.单次托管最长秒数"
        )
        combination = require_mapping(rule.get("组合规则"), "托管.组合规则")
        minimum_activities = positive_int(
            combination.get("最少活动数"), "托管.组合规则.最少活动数"
        )
        maximum_activities = positive_int(
            combination.get("最多活动数"), "托管.组合规则.最多活动数"
        )
        if combination.get("允许重复") is not True:
            raise JsonDataError("托管组合必须允许活动重复")
        if minimum_activities > maximum_activities:
            raise JsonDataError("托管组合最少活动数不能大于最多活动数")
        if maximum_seconds % activity_seconds:
            raise JsonDataError("单次托管最长时间必须是活动时长的整数倍")
        if maximum_batch_units * activity_seconds > maximum_seconds:
            raise JsonDataError("托管每批最长时间不能超过单次托管最长时间")

        if set(control_states) != {"自主", "托管中"}:
            raise JsonDataError("托管.控制状态必须完整包含自主和托管中")
        if set(mode_names) != {"personal", "team", "sect"}:
            raise JsonDataError("托管.同行类型必须完整包含personal,team,sect")
        if set(role_names) != {"personal", "leader", "follower"}:
            raise JsonDataError("托管.托管身份定义不完整")
        if context_fields != {
            "托管编号",
            "托管身份",
            "托管领队",
            "同行类型",
            "同行编号",
        }:
            raise JsonDataError("托管.上下文字段定义不完整")

        activities = self._load_activities(rule.get("活动"))
        for name, state_id in control_states.items():
            state = self._data.entity("人物状态", state_id)
            if state.get("名称") != name:
                raise JsonDataError(f"托管控制状态与人物状态不一致:{name }")

        self._control_states = MappingProxyType(control_states)
        self._mode_names = MappingProxyType(mode_names)
        self._role_names = MappingProxyType(role_names)
        self._activities = MappingProxyType(activities)
        self._context_fields = context_fields
        self._activity_seconds = activity_seconds
        self._maximum_seconds = maximum_seconds
        self._minimum_activities = minimum_activities
        self._maximum_activities = maximum_activities
        self._maximum_batch_units = maximum_batch_units
        self._initialized = True
        return self.status()

    def status(self) -> HostingServiceStatus:
        return HostingServiceStatus(
            self._initialized,
            self._control_states,
            tuple(self._activities),
            self._activity_seconds,
            self._maximum_seconds,
            self._maximum_activities,
            self._maximum_batch_units,
        )

    def normalize_activities(self, values: Sequence[object]) -> tuple[str, ...]:
        self._require_initialized()
        result = tuple(str(value or "").strip() for value in values)
        if len(result) < self._minimum_activities:
            raise HostingError("too_few_activities", activity_limit=self._minimum_activities)
        if len(result) > self._maximum_activities:
            raise HostingError("too_many_activities", activity_limit=self._maximum_activities)
        if any(not value or value not in self._activities for value in result):
            raise HostingError("unknown_activity")
        return result

    async def start(
        self,
        game_user_id: str,
        request_id: str,
        activities: Sequence[object],
        *,
        now: datetime | None = None,
    ) -> HostingSession:
        self._require_initialized()
        user = nonempty_text(game_user_id, "game_user_id")
        request = nonempty_text(request_id, "request_id")
        sequence = self.normalize_activities(activities)
        try:
            return await self._start_plan(user, request, sequence, now=now)
        except (HostingError, PlayerStateConflictError, StateConflictError, IdempotencyConflictError):
            committed = await self._database.committed_transaction(user, request)
            if committed is not None:
                if committed.receipt.business_type != "托管:启动":
                    raise HostingError("request_conflict") from None
                replay = _session_from_payload(committed.payload)
                if replay.activities != sequence:
                    raise HostingError("request_conflict") from None
                return replay
            raise

    async def _start_plan(
        self,
        game_user_id: str,
        request_id: str,
        activities: Sequence[object],
        *,
        now: datetime | None = None,
    ) -> HostingSession:
        self._require_initialized()
        normalized_user = nonempty_text(game_user_id, "game_user_id")
        normalized_request = nonempty_text(request_id, "request_id")
        sequence = self.normalize_activities(activities)
        committed = await self._database.committed_transaction(
            normalized_user, normalized_request
        )
        if committed is not None:
            if committed.receipt.business_type != "托管:启动":
                raise HostingError("request_conflict")
            replay = _session_from_payload(committed.payload)
            if replay.activities != sequence:
                raise HostingError("request_conflict")
            return replay

        try:
            group = await self._action_group.resolve(normalized_user)
        except ActionGroupError as exc:
            raise HostingError(exc.code) from exc
        if group.mode != "personal" and group.leader_user_id != normalized_user:
            raise HostingError("member_cannot_start")
        snapshots = await self._player_state.current_many(group.participant_user_ids)
        if len(snapshots) != len(group.participant_user_ids):
            raise HostingError("state_incomplete")
        try:
            guards = await self._action_group.plan_guard(group, "可开启托管")
        except ActionGroupError as exc:
            for snapshot in snapshots:
                guard = await self._player_state.authorize(
                    snapshot.game_user_id, "可开启托管"
                )
                if not guard.allowed:
                    raise HostingError(
                        "already_hosting"
                        if snapshot.states[CONTROL_TYPE].state_id
                        == self._control_states["托管中"]
                        else "participant_busy"
                    ) from exc
            raise HostingError("group_changed") from exc

        started_at = utc(now, label="托管时间", naive="reject")
        digest = hashlib.sha256(
            f"{normalized_user }\0{normalized_request }".encode()
        ).hexdigest()[:24]
        session_id = f"host-{digest }"
        value = {
            "名称": session_id,
            "托管编号": session_id,
            "发起用户": normalized_user,
            "托管领队": group.leader_user_id,
            "参与用户": list(group.participant_user_ids),
            "同行类型": group.mode,
            "同行编号": group.action_group_id,
            "活动顺序": list(sequence),
            "当前序号": 0,
            "剩余活动": _activity_counts(sequence),
            "当前批活动": None,
            "当前批单位": 0,
            "上一批活动": None,
            "当前阶段": WAIT_START,
            "下次触发时间": started_at.isoformat(),
            "开始时间": started_at.isoformat(),
            "到期时间": (
                started_at + timedelta(seconds=self._maximum_seconds)
            ).isoformat(),
            "完成循环": 0,
            "执行次数": 0,
            "运行状态": RUNNING,
            "当前命令": None,
            "当前请求": None,
            "最近错误": None,
            "最近提示": "首项活动将在片刻后自动开始。",
        }
        operations = [
            SharedEntityMutation(PLAN_ENTITY_TYPE, session_id, value, 0),
        ]
        for snapshot in snapshots:
            operations.append(
                (
                    await self._player_state.plan_transition(
                        StateTransitionCommand(
                            snapshot.game_user_id,
                            "托管计划",
                            CONTROL_TYPE,
                            self._control_states["托管中"],
                            self._control_context(
                                group, snapshot.game_user_id, session_id
                            ),
                            expected_version=snapshot.version,
                        ),
                        snapshot=snapshot,
                    )
                ).mutation
            )
        operations.extend(row for row in guards if not isinstance(row, StateMutation))
        try:
            operations = self._player_state.merge_guard(
                tuple(row for row in guards if isinstance(row, StateMutation)), operations,
            )
        except PlayerStateConflictError as exc:
            raise HostingError("group_changed") from exc
        try:
            await self._database.commit(TransactionCommand(
                game_user_id=normalized_user,
                request_id=normalized_request,
                business_type="托管:启动",
                operations=tuple(operations),
                payload={"计划": value},
            ))
        except (StateConflictError, IdempotencyConflictError):
            committed = await self._database.committed_transaction(normalized_user, normalized_request)
            if committed is None:
                raise HostingError("group_changed") from None
            if committed.receipt.business_type != "托管:启动":
                raise HostingError("request_conflict") from None
        committed = await self._database.committed_transaction(normalized_user, normalized_request)
        if committed is None:
            raise HostingError("transaction_invalid")
        replay = _session_from_payload(committed.payload)
        if replay.activities != sequence:
            raise HostingError("request_conflict")
        return replay

    async def current(self, game_user_id: str) -> HostingSession | None:
        self._require_initialized()
        normalized = nonempty_text(game_user_id, "game_user_id")
        snapshot = await self._player_state.current(normalized)
        if (
            snapshot is None
            or snapshot.states[CONTROL_TYPE].state_id != self._control_states["托管中"]
        ):
            return None
        session_id = str(
            snapshot.states[CONTROL_TYPE].context.get("托管编号") or ""
        ).strip()
        if not session_id:
            raise HostingError("session_invalid")
        record = await self._database.get_shared_entity(PLAN_ENTITY_TYPE, session_id)
        if record is None:
            raise HostingError("session_invalid")
        session = _session_from_value(record.value)
        if normalized not in session.participant_user_ids:
            raise HostingError("session_invalid")
        return session

    async def latest(self, game_user_id: str) -> HostingSession | None:
        self._require_initialized()
        snapshot = await self._database.get(
            StateAddress(
                nonempty_text(game_user_id, "game_user_id"), LATEST_STATE, LATEST_KEY
            )
        )
        return _session_from_value(snapshot.value) if snapshot is not None else None

    async def cancel(self, game_user_id: str, request_id: str) -> HostingSession:
        self._require_initialized()
        user = nonempty_text(game_user_id, "game_user_id")
        request = nonempty_text(request_id, "request_id")
        try:
            return await self._cancel_plan(user, request)
        except (HostingError, StateConflictError, IdempotencyConflictError):
            committed = await self._database.committed_transaction(user, request)
            if committed is None:
                raise
            if committed.receipt.business_type != "托管:取消":
                raise HostingError("request_conflict") from None
            return _session_from_payload(committed.payload)

    async def _cancel_plan(self, game_user_id: str, request_id: str) -> HostingSession:
        self._require_initialized()
        normalized_user = nonempty_text(game_user_id, "game_user_id")
        normalized_request = nonempty_text(request_id, "request_id")
        # 取消可能与本地驱动器认领/完成同一时间发生。每次冲突都重新读取
        # 计划和参与者状态，最多短重试三次；不持有进程锁，避免阻塞其他玩家。
        for attempt in range(3):
            committed = await self._database.committed_transaction(
                normalized_user, normalized_request
            )
            if committed is not None:
                if committed.receipt.business_type != "托管:取消":
                    raise HostingError("request_conflict")
                return _session_from_payload(committed.payload)
            session = await self.current(normalized_user)
            if session is None:
                raise HostingError("not_hosting")
            if normalized_user != session.leader_user_id:
                raise HostingError("member_cannot_cancel")
            record = await self._database.get_shared_entity(
                PLAN_ENTITY_TYPE, session.session_id
            )
            if record is None:
                raise HostingError("session_invalid")
            session = _session_from_value(record.value)
            if normalized_user != session.leader_user_id:
                raise HostingError("member_cannot_cancel")
            finished = materialize(record.value)
            finished.update(
                {
                    "运行状态": "已取消",
                    "下次触发时间": None,
                    "当前命令": None,
                    "当前请求": None,
                    "当前批活动": None,
                    "当前批单位": 0,
                    "最近错误": None,
                    "最近提示": "托管已经取消，进行中的活动已经结束。",
                }
            )
            operations = await self._release_operations(session)
            operations.extend(await self._latest_operations(session, finished))
            operations.append(
                SharedEntityMutation(
                    PLAN_ENTITY_TYPE, session.session_id, None, record.version
                )
            )
            try:
                await self._database.commit(
                    TransactionCommand(
                        game_user_id=normalized_user,
                        request_id=normalized_request,
                        business_type="托管:取消",
                        operations=tuple(operations),
                        payload={"计划": finished},
                    )
                )
            except StateConflictError:
                if attempt < 2:
                    await asyncio.sleep(0)
                    continue
                raise HostingError("cancel_conflict") from None
            return _session_from_value(finished)
        raise HostingError("cancel_conflict")

    async def resume(
        self, game_user_id: str, request_id: str, *, now: datetime | None = None
    ) -> HostingSession:
        self._require_initialized()
        user = nonempty_text(game_user_id, "game_user_id")
        request = nonempty_text(request_id, "request_id")
        try:
            return await self._resume_plan(user, request, now=now)
        except (HostingError, StateConflictError, IdempotencyConflictError):
            committed = await self._database.committed_transaction(user, request)
            if committed is None:
                raise
            if committed.receipt.business_type != "托管:恢复":
                raise HostingError("request_conflict") from None
            return _session_from_payload(committed.payload)

    async def _resume_plan(
        self, game_user_id: str, request_id: str, *, now: datetime | None = None
    ) -> HostingSession:
        self._require_initialized()
        normalized_user = nonempty_text(game_user_id, "game_user_id")
        normalized_request = nonempty_text(request_id, "request_id")
        committed = await self._database.committed_transaction(
            normalized_user, normalized_request
        )
        if committed is not None:
            if committed.receipt.business_type != "托管:恢复":
                raise HostingError("request_conflict")
            return _session_from_payload(committed.payload)
        session = await self.current(normalized_user)
        if session is None:
            raise HostingError("not_hosting")
        if normalized_user != session.leader_user_id:
            raise HostingError("member_cannot_resume")
        if session.status != PAUSED:
            raise HostingError("not_paused")
        await self._validate_action_group(session)
        record = await self._database.get_shared_entity(
            PLAN_ENTITY_TYPE, session.session_id
        )
        if record is None:
            raise HostingError("session_invalid")
        value = materialize(record.value)
        value.update(
            {
                "运行状态": RUNNING,
                "下次触发时间": utc(now, label="托管时间", naive="reject").isoformat(),
                "最近错误": None,
                "最近提示": f"托管已经恢复，将继续{session .current_activity }。",
            }
        )
        await self._database.commit(
            TransactionCommand(
                normalized_user,
                normalized_request,
                "托管:恢复",
                (
                    SharedEntityMutation(
                        PLAN_ENTITY_TYPE, session.session_id, value, record.version
                    ),
                ),
                {"计划": value},
            )
        )
        committed = await self._database.committed_transaction(normalized_user, normalized_request)
        if committed is None:
            raise HostingError("transaction_invalid")
        return _session_from_payload(committed.payload)

    async def active_plans(self) -> tuple[HostingSession, ...]:
        self._require_initialized()
        return tuple(
            session
            for record in await self._database.list_shared_entities(PLAN_ENTITY_TYPE)
            if (session := _session_from_value(record.value)).status == RUNNING
        )

    async def claim_execution(
        self, session_id: str, *, now: datetime | None = None
    ) -> HostingExecution | None:
        self._require_initialized()
        record = await self._database.get_shared_entity(
            PLAN_ENTITY_TYPE, nonempty_text(session_id, "托管编号")
        )
        if record is None:
            return None
        session = _session_from_value(record.value)
        if session.status != RUNNING:
            return None
        current = utc(now, label="托管时间", naive="reject")
        try:
            await self._validate_action_group(session)
        except HostingError as exc:
            await self._pause_record(record, session, exc.code)
            return None
        if session.phase in {EXECUTE_START, EXECUTE_END}:
            return self._execution_from_value(record.value, current)
        if session.next_trigger_at is None or session.next_trigger_at > current:
            return None
        if session.phase == WAIT_START:
            if session.expires_at is not None and current >= session.expires_at:
                return await self._settle_or_finish(
                    record,
                    session,
                    current,
                    "托管已达到24小时上限。",
                )
            activity_name, units = self._select_batch(session, current)
            if units <= 0:
                return await self._settle_or_finish(
                    record,
                    session,
                    current,
                    "托管剩余时间不足一个完整单位，本次托管结束。",
                )
        else:
            activity_name = session.current_activity
            units = session.batch_units or 1

        activity = self._activities[activity_name]
        execution_phase = EXECUTE_START if session.phase == WAIT_START else EXECUTE_END
        command = (
            activity.start_command
            if execution_phase == EXECUTE_START
            else activity.end_command
        )
        count = session.execution_count + 1
        request_id = f"{session .session_id }-{count :06d}-{execution_phase }"
        value = materialize(record.value)
        if execution_phase == EXECUTE_START:
            value["剩余活动"] = _remaining_counts(session)
        value.update(
            {
                "当前阶段": execution_phase,
                "当前批活动": activity_name,
                "当前批单位": units,
                "执行次数": count,
                "当前命令": command,
                "当前请求": request_id,
                "下次触发时间": current.isoformat(),
                "最近错误": None,
                "最近提示": (
                    f"正在自动执行“{command}”（本批 {units} 个 "
                    f"{self._unit_label()}单位）。"
                ),
            }
        )
        try:
            await self._database.commit(
                TransactionCommand(
                    session.leader_user_id,
                    f"claim-{request_id }",
                    "托管:认领步骤",
                    (
                        SharedEntityMutation(
                            PLAN_ENTITY_TYPE,
                            session.session_id,
                            value,
                            record.version,
                        ),
                    ),
                    {"托管编号": session.session_id, "当前请求": request_id},
                )
            )
        except (StateConflictError, IdempotencyConflictError):
            return None
        return HostingExecution(
            session.session_id,
            session.leader_user_id,
            session.participant_user_ids,
            activity_name,
            execution_phase,
            command,
            request_id,
            current,
            units,
        )

    async def set_next_batch(
        self,
        session_id: str,
        activity: str,
        units: int,
        *,
        expected_execution_count: int | None = None,
        now: datetime | None = None,
    ) -> HostingSession | None:
        """原子写入尚未选定的下一批，旧步骤上的规划不能落到新批次。"""

        self._require_initialized()
        normalized_activity = str(activity or "").strip()
        if normalized_activity not in self._activities:
            raise HostingError("unknown_activity")
        if (
            isinstance(units, bool)
            or not isinstance(units, int)
            or units < 1
            or units > self._maximum_batch_units
        ):
            raise HostingError("batch_units_invalid")
        record = await self._database.get_shared_entity(
            PLAN_ENTITY_TYPE, nonempty_text(session_id, "托管编号")
        )
        if record is None:
            return None
        session = _session_from_value(record.value)
        if (
            session.status != RUNNING
            or session.phase != WAIT_START
            or (session.batch_activity and session.batch_units > 0)
            or (
                expected_execution_count is not None
                and session.execution_count != expected_execution_count
            )
        ):
            return None
        current = utc(now, label="托管时间", naive="reject")
        if session.expires_at is not None and current >= session.expires_at:
            return None
        remaining = _remaining_counts(session)
        if units > remaining.get(normalized_activity, 0):
            raise HostingError("too_many_units")
        value = materialize(record.value)
        value.update(
            {
                "当前批活动": normalized_activity,
                "剩余活动": remaining,
                "当前批单位": units,
                "当前阶段": WAIT_START,
                "下次触发时间": current.isoformat(),
                "当前命令": None,
                "当前请求": None,
                "最近错误": None,
                "最近提示": (
                    f"下一批：{normalized_activity} {units} 个"
                    f"{self._unit_label()}单位。"
                ),
            }
        )
        try:
            await self._database.commit(
                TransactionCommand(
                    session.leader_user_id,
                    f"plan-{session.session_id}-{record.version}",
                    "托管:选择批次",
                    (
                        SharedEntityMutation(
                            PLAN_ENTITY_TYPE,
                            session.session_id,
                            value,
                            record.version,
                        ),
                    ),
                    {"计划": value},
                )
            )
        except (StateConflictError, IdempotencyConflictError):
            return None
        return _session_from_value(value)

    async def claim_cancel_settlement(
        self, session_id: str, *, now: datetime | None = None
    ) -> HostingExecution | None:
        """取消前强制认领当前批的结束步。

        只在运行中、当前阶段为待结束/执行结束、且活动行为已经开始时生效；
        待开始/执行开始还没有可结算的行为，返回 None，交由取消正常收尾。
        """

        self._require_initialized()
        record = await self._database.get_shared_entity(
            PLAN_ENTITY_TYPE, nonempty_text(session_id, "托管编号")
        )
        if record is None:
            return None
        session = _session_from_value(record.value)
        current = utc(now, label="托管时间", naive="reject")
        return await self._claim_settlement(
            record, session, current, reason="cancel"
        )

    async def _claim_settlement(
        self,
        record: SharedEntityRecord,
        session: HostingSession,
        current: datetime,
        *,
        reason: str,
        allow_wait_start: bool = False,
    ) -> HostingExecution | None:
        """把当前批改写成一次结束步；已有结束步时原样返回。"""

        if session.status != RUNNING:
            return None
        allowed = {WAIT_END, EXECUTE_END}
        if allow_wait_start:
            allowed.add(WAIT_START)
        if session.phase not in allowed:
            return None
        try:
            await self._validate_action_group(session)
        except HostingError:
            return None
        if not await self._behavior_started(session):
            return None
        if session.phase == EXECUTE_END:
            # 已经认领结束步：直接复用原执行，活动侧按原请求幂等。
            return self._execution_from_value(record.value, current)

        activity = self._activities[session.current_activity]
        request_id = f"{session.session_id}-{reason}-settle"
        value = materialize(record.value)
        value.update(
            {
                "当前阶段": EXECUTE_END,
                "当前命令": activity.end_command,
                "当前请求": request_id,
                "下次触发时间": current.isoformat(),
                "最近错误": None,
                "最近提示": (
                    f"托管{'取消' if reason == 'cancel' else '到期'}前"
                    "先结算本批已完成的整单位。"
                ),
            }
        )
        try:
            await self._database.commit(
                TransactionCommand(
                    session.leader_user_id,
                    f"claim-{request_id}",
                    "托管:结算认领",
                    (
                        SharedEntityMutation(
                            PLAN_ENTITY_TYPE,
                            session.session_id,
                            value,
                            record.version,
                        ),
                    ),
                    {"托管编号": session.session_id, "当前请求": request_id},
                )
            )
        except (StateConflictError, IdempotencyConflictError):
            latest = await self._database.get_shared_entity(
                PLAN_ENTITY_TYPE, session.session_id
            )
            if latest is None:
                return None
            latest_session = _session_from_value(latest.value)
            if (
                latest_session.status == RUNNING
                and latest_session.phase == EXECUTE_END
            ):
                return self._execution_from_value(latest.value, current)
            return None
        return self._execution_from_value(value, current)

    def matches_activity_state(self, activity_name: str, state_id: str) -> bool:
        """按托管规则识别用户正在进行的活动。"""
        activity = self._activities.get(activity_name)
        return activity is not None and activity.state_id == state_id

    async def authorize_execution(
        self,
        *,
        game_user_id: str,
        request_id: str,
        activity: str,
        phase: str,
    ) -> bool:
        return await self.plan_execution_guard(
            game_user_id=game_user_id, request_id=request_id,
            activity=activity, phase=phase,
        ) is not None

    async def plan_execution_guard(
        self,
        *,
        game_user_id: str,
        request_id: str,
        activity: str,
        phase: str,
    ) -> tuple[int, SharedEntityMutation] | None:
        """返回已认领批次的单位数与事务只读校验。"""
        if not self._initialized or phase not in {"start", "end"}:
            return None
        snapshot = await self._player_state.current(str(game_user_id or "").strip())
        if (
            snapshot is None
            or snapshot.states[CONTROL_TYPE].state_id != self._control_states["托管中"]
        ):
            return None
        session_id = str(
            snapshot.states[CONTROL_TYPE].context.get("托管编号") or ""
        ).strip()
        record = await self._database.get_shared_entity(PLAN_ENTITY_TYPE, session_id)
        if record is None:
            return None
        session = _session_from_value(record.value)
        expected_phase = EXECUTE_START if phase == "start" else EXECUTE_END
        if (
            session.status != RUNNING
            or session.leader_user_id != game_user_id
            or session.current_activity != activity
            or session.phase != expected_phase
            or str(record.value.get("当前请求") or "") != request_id
        ):
            return None
        try:
            await self._validate_action_group(session)
        except HostingError:
            return None
        return session.batch_units or 1, SharedEntityMutation(
            PLAN_ENTITY_TYPE, session.session_id, record.value, record.version, check_only=True,
        )

    async def verify_execution(self, execution: HostingExecution) -> bool:
        record = await self._database.get_shared_entity(PLAN_ENTITY_TYPE, execution.session_id)
        if record is None or not self._matches_execution(record, execution):
            return False
        try:
            await self._validate_action_group(_session_from_value(record.value))
        except HostingError:
            return False
        activity = self._activities.get(execution.activity)
        if activity is None:
            return False
        snapshots = await self._player_state.current_many(
            execution.participant_user_ids
        )
        if len(snapshots) != len(execution.participant_user_ids):
            return False
        expected = (
            activity.state_id
            if execution.phase == EXECUTE_START
            else activity.end_state_id
        )
        return all(
            snapshot.states["行为"].state_id == expected for snapshot in snapshots
        )

    async def complete_execution(
        self,
        execution: HostingExecution,
        *,
        success: bool,
        error: str = "",
        now: datetime | None = None,
    ) -> HostingSession | None:
        self._require_initialized()
        record = await self._database.get_shared_entity(
            PLAN_ENTITY_TYPE, execution.session_id
        )
        if record is None:
            return None
        session = _session_from_value(record.value)
        if not self._matches_execution(record, execution):
            return session
        try:
            await self._validate_action_group(session)
        except HostingError as exc:
            return await self._pause_record(record, session, exc.code)
        if not success:
            return await self._pause_record(
                record,
                session,
                _clean_error(error) or f"“{execution .command }”没有完成。",
            )

        current = utc(now, label="托管时间", naive="reject")
        units = max(1, execution.units)
        value = materialize(record.value)
        value["当前命令"] = None
        value["当前请求"] = None
        value["最近错误"] = None
        if execution.phase == EXECUTE_START:
            span = self._span_label(units * self._activity_seconds)
            value.update(
                {
                    "当前阶段": WAIT_END,
                    "下次触发时间": (
                        current + timedelta(seconds=units * self._activity_seconds)
                    ).isoformat(),
                    "最近提示": (
                        f"{execution.activity}已经开始，本批 {units} 个 "
                        f"{self._unit_label()}单位，将在 {span}后执行“"
                        f"{self._activities[execution.activity].end_command}”。"
                    ),
                }
            )
        else:
            remaining = dict(_remaining_counts(session))
            cycle_count = session.cycle_count
            if "剩余活动" not in record.value:
                cycles, next_index = divmod(
                    session.current_index + units, len(session.activities)
                )
                cycle_count += cycles
                remaining = _activity_counts(session.activities[next_index:])
            else:
                remaining[execution.activity] = max(
                    0, remaining.get(execution.activity, 0) - units
                )
                if not any(remaining.values()):
                    remaining = _activity_counts(session.activities)
                    cycle_count += 1
            if session.expires_at is not None and current >= session.expires_at:
                finished = materialize(record.value)
                finished.update(
                    {
                        "剩余活动": remaining,
                        "完成循环": cycle_count,
                        "当前批活动": None,
                        "当前批单位": 0,
                        "上一批活动": execution.activity,
                    }
                )
                return await self._finish_plan(
                    replace(record, value=finished),
                    session,
                    (
                        f"{execution.activity}本批 {units} 个"
                        f"{self._unit_label()}单位已经完成，"
                        "本次托管达到24小时上限。"
                    ),
                    request_id=f"complete-{execution.request_id}",
                )
            value.update(
                {
                    "剩余活动": remaining,
                    "当前阶段": WAIT_START,
                    "下次触发时间": current.isoformat(),
                    "完成循环": cycle_count,
                    "当前批活动": None,
                    "当前批单位": 0,
                    "上一批活动": execution.activity,
                    "最近提示": (
                        f"{execution.activity}本批 {units} 个"
                        f"{self._unit_label()}单位已经完成，"
                        "下一批由状态规划。"
                    ),
                }
            )
        try:
            await self._database.commit(
                TransactionCommand(
                    session.leader_user_id,
                    f"complete-{execution .request_id }",
                    "托管:完成步骤",
                    (
                        SharedEntityMutation(
                            PLAN_ENTITY_TYPE,
                            session.session_id,
                            value,
                            record.version,
                        ),
                    ),
                    {"计划": value},
                )
            )
        except (StateConflictError, IdempotencyConflictError):
            latest = await self._database.get_shared_entity(
                PLAN_ENTITY_TYPE, session.session_id
            )
            return _session_from_value(latest.value) if latest is not None else None
        return _session_from_value(value)

    def _load_activities(self, raw: object) -> dict[str, HostingActivity]:
        definitions = require_mapping(raw, "托管.活动")
        result: dict[str, HostingActivity] = {}
        commands: set[str] = set()
        for raw_name, raw_definition in definitions.items():
            name = nonempty_text(raw_name, "托管.活动名称")
            definition = require_mapping(raw_definition, f"托管.活动.{name }")
            state_id = nonempty_text(
                definition.get("行为状态"), f"托管.活动.{name }.行为状态"
            )
            state = self._data.entity("人物状态", state_id)
            if self._player_state.state_type(state_id) != "行为":
                raise JsonDataError(f"托管活动{name }没有引用行为状态")
            end_state_id = nonempty_text(
                state.get("结束后"), f"托管.活动.{name }.结束后"
            )
            start_command = nonempty_text(
                definition.get("开始命令"), f"托管.活动.{name }.开始命令"
            )
            end_command = nonempty_text(
                definition.get("结束命令"), f"托管.活动.{name }.结束命令"
            )
            if start_command in commands or end_command in commands:
                raise JsonDataError("不同托管活动不能复用开始或结束命令")
            commands.update((start_command, end_command))
            result[name] = HostingActivity(
                name, state_id, end_state_id, start_command, end_command
            )
        if not result:
            raise JsonDataError("托管必须至少定义一个活动")
        return result

    def _control_context(
        self, group: ActionGroup, game_user_id: str, session_id: str
    ) -> dict[str, object]:
        role = (
            self._role_names["personal"]
            if group.mode == "personal"
            else self._role_names[
                "leader" if game_user_id == group.leader_user_id else "follower"
            ]
        )
        return {
            "托管编号": session_id,
            "托管身份": role,
            "托管领队": group.leader_user_id if group.mode != "personal" else None,
            "同行类型": self._mode_names[group.mode],
            "同行编号": group.action_group_id or None,
        }

    async def _validate_action_group(self, session: HostingSession) -> None:
        try:
            group = await self._action_group.group_for_user(session.leader_user_id)
        except ActionGroupError as exc:
            raise HostingError(exc.code) from exc
        if (
            group.mode != session.mode
            or group.leader_user_id != session.leader_user_id
            or group.participant_user_ids != session.participant_user_ids
            or group.action_group_id != session.action_group_id
        ):
            raise HostingError("group_changed")
        snapshots = await self._player_state.current_many(session.participant_user_ids)
        if len(snapshots) != len(session.participant_user_ids):
            raise HostingError("state_incomplete")
        for snapshot in snapshots:
            control = snapshot.states[CONTROL_TYPE]
            if (control.state_id != self._control_states["托管中"]
                    or dict(control.context) != self._control_context(group, snapshot.game_user_id, session.session_id)):
                raise HostingError("session_invalid")

    def _matches_execution(self, record: SharedEntityRecord, execution: HostingExecution) -> bool:
        session = _session_from_value(record.value)
        return bool(session.status == RUNNING
                    and session.phase in {EXECUTE_START, EXECUTE_END}
                    and execution.session_id == session.session_id
                    and execution.leader_user_id == session.leader_user_id
                    and execution.participant_user_ids == session.participant_user_ids
                    and execution.activity == session.current_activity
                    and execution.phase == session.phase
                    and execution.request_id == record.value.get("当前请求")
                    and execution.command == record.value.get("当前命令")
                    and execution.units == (session.batch_units or 1))

    async def _release_operations(self, session: HostingSession) -> list:
        snapshots = await self._player_state.current_many(session.participant_user_ids)
        if len(snapshots) != len(session.participant_user_ids):
            raise HostingError("state_incomplete")
        activity = self._activities[session.current_activity]
        operations = []
        for snapshot in snapshots:
            control = snapshot.states[CONTROL_TYPE]
            if control.state_id == self._control_states["自主"]:
                continue
            if (
                control.state_id != self._control_states["托管中"]
                or control.context.get("托管编号") != session.session_id
            ):
                raise HostingError("session_invalid")
            # 行为还停在本次活动的“进行中”状态时，同事务切回该状态的“结束后”；
            # 空闲或别的行为可能是玩家自己的，不能强改。
            reset_behavior = snapshot.states["行为"].state_id == activity.state_id
            if reset_behavior:
                behavior = await self._player_state.plan_transition(
                    StateTransitionCommand(
                        snapshot.game_user_id,
                        "托管计划",
                        "行为",
                        activity.end_state_id,
                        {},
                        expected_version=snapshot.version,
                    ),
                    snapshot=snapshot,
                )
                value = materialize(behavior.mutation.value)
                value[CONTROL_TYPE] = {
                    "状态编号": self._control_states["自主"],
                    "上下文": {},
                }
                operations.append(
                    StateMutation(
                        snapshot.game_user_id,
                        behavior.mutation.state_type,
                        behavior.mutation.state_key,
                        value,
                        snapshot.version,
                    )
                )
            else:
                operations.append(
                    (
                        await self._player_state.plan_transition(
                            StateTransitionCommand(
                                snapshot.game_user_id,
                                "托管计划",
                                CONTROL_TYPE,
                                self._control_states["自主"],
                                {},
                                expected_version=snapshot.version,
                            ),
                            snapshot=snapshot,
                        )
                    ).mutation
                )
        return operations

    def _select_batch(
        self, session: HostingSession, current: datetime
    ) -> tuple[str, int]:
        """优先使用规划覆盖，没有覆盖时按剩余活动顺序取第一批。"""

        remaining = _remaining_counts(session)
        if not any(remaining.values()):
            return "", 0
        activity = ""
        if session.batch_activity and remaining.get(session.batch_activity, 0) > 0:
            activity = session.batch_activity
        if not activity:
            activity = next(
                (name for name in session.activities if remaining.get(name, 0) > 0),
                "",
            )
        if not activity:
            return "", 0
        units = session.batch_units if activity == session.batch_activity else 0
        if units <= 0:
            units = remaining.get(activity, 0)
        units = min(
            units, remaining.get(activity, 0), self._maximum_batch_units
        )
        if session.expires_at is not None:
            seconds = int((session.expires_at - current).total_seconds())
            units = min(units, max(0, seconds) // self._activity_seconds)
        return activity, max(0, units)

    async def _behavior_started(self, session: HostingSession) -> bool:
        """全体参与者的行为槽都停在本次活动的“进行中”状态。"""

        activity = self._activities.get(session.current_activity)
        if activity is None:
            return False
        snapshots = await self._player_state.current_many(
            session.participant_user_ids
        )
        if len(snapshots) != len(session.participant_user_ids):
            return False
        return all(
            snapshot.states["行为"].state_id == activity.state_id
            for snapshot in snapshots
        )

    async def _settle_or_finish(
        self,
        record: SharedEntityRecord,
        session: HostingSession,
        current: datetime,
        message: str,
    ) -> HostingExecution | None:
        """到期/不足整单位收尾前，能结算当前批就先结算，再按原路径收尾。"""

        if await self._behavior_started(session):
            execution = await self._claim_settlement(
                record,
                session,
                current,
                reason="expire",
                allow_wait_start=True,
            )
            if execution is not None:
                return execution
        await self._finish_plan(record, session, message)
        return None

    def _unit_label(self) -> str:
        return self._span_label(self._activity_seconds)

    @staticmethod
    def _span_label(seconds: int) -> str:
        if seconds % 60 == 0:
            return f"{seconds // 60} 分钟"
        return f"{seconds} 秒"

    async def _latest_operations(
        self, session: HostingSession, value: Mapping[str, object]
    ) -> list[StateMutation]:
        operations = []
        for game_user_id in session.participant_user_ids:
            previous = await self._database.get(
                StateAddress(game_user_id, LATEST_STATE, LATEST_KEY)
            )
            operations.append(
                StateMutation(
                    game_user_id,
                    LATEST_STATE,
                    LATEST_KEY,
                    materialize(value),
                    previous.version if previous is not None else 0,
                )
            )
        return operations

    async def _pause_record(
        self,
        record: SharedEntityRecord,
        session: HostingSession,
        error: str,
    ) -> HostingSession:
        value = materialize(record.value)
        phase = value.get("当前阶段")
        if phase == EXECUTE_START:
            value["当前阶段"] = WAIT_START
        elif phase == EXECUTE_END:
            value["当前阶段"] = WAIT_END
        value.update(
            {
                "运行状态": PAUSED,
                "下次触发时间": None,
                "当前命令": None,
                "当前请求": None,
                "最近错误": error,
                "最近提示": f"托管已经暂停：{error }",
            }
        )
        try:
            await self._database.commit(
                TransactionCommand(
                    session.leader_user_id,
                    f"pause-{session.session_id}-{record.version}",
                    "托管:暂停",
                    (
                        SharedEntityMutation(
                            PLAN_ENTITY_TYPE,
                            session.session_id,
                            value,
                            record.version,
                        ),
                    ),
                    {"计划": value},
                )
            )
        except (StateConflictError, IdempotencyConflictError):
            latest = await self._database.get_shared_entity(
                PLAN_ENTITY_TYPE, session.session_id
            )
            if latest is not None:
                return _session_from_value(latest.value)
        return _session_from_value(value)

    async def _finish_plan(
        self,
        record: SharedEntityRecord,
        session: HostingSession,
        message: str,
        *,
        request_id: str | None = None,
    ) -> HostingSession:
        finished = materialize(record.value)
        finished.update(
            {
                "运行状态": "已到期",
                "下次触发时间": None,
                "当前命令": None,
                "当前请求": None,
                "当前批活动": None,
                "当前批单位": 0,
                "最近错误": None,
                "最近提示": message,
            }
        )
        operations = await self._release_operations(session)
        operations.extend(await self._latest_operations(session, finished))
        operations.append(
            SharedEntityMutation(
                PLAN_ENTITY_TYPE, session.session_id, None, record.version
            )
        )
        await self._database.commit(
            TransactionCommand(
                session.leader_user_id,
                request_id or f"expire-{session .session_id }",
                "托管:到期",
                tuple(operations),
                {"计划": finished, "提示": message},
            )
        )
        return _session_from_value(finished)

    def _execution_from_value(
        self, value: Mapping[str, object], current: datetime
    ) -> HostingExecution:
        session = _session_from_value(value)
        command = nonempty_text(value.get("当前命令"), "托管计划.当前命令")
        request_id = nonempty_text(value.get("当前请求"), "托管计划.当前请求")
        return HostingExecution(
            session.session_id,
            session.leader_user_id,
            session.participant_user_ids,
            session.current_activity,
            session.phase,
            command,
            request_id,
            current,
            session.batch_units or 1,
        )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("托管核心微服务尚未初始化")


def _activity_counts(activities: Sequence[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in activities:
        counts[name] = counts.get(name, 0) + 1
    return counts


def _remaining_counts(session: HostingSession) -> dict[str, int]:
    if session.remaining_activities:
        return {
            str(name): nonnegative_int(count, "托管计划.剩余活动")
            for name, count in session.remaining_activities.items()
        }
    return _activity_counts(session.activities)


def _session_from_payload(payload: Mapping[str, object]) -> HostingSession:
    raw = payload["计划"]
    return _session_from_value(require_mapping(raw, "托管事务.计划"))


def _session_from_value(value: Mapping[str, object]) -> HostingSession:
    activities = _strings(value.get("活动顺序"), "托管计划.活动顺序")
    current_index = nonnegative_int(value.get("当前序号"), "托管计划.当前序号")
    if current_index >= len(activities):
        raise HostingError("transaction_invalid")
    phase = nonempty_text(value.get("当前阶段"), "托管计划.当前阶段")
    if phase not in PHASES:
        raise HostingError("transaction_invalid")
    status = nonempty_text(value.get("运行状态"), "托管计划.运行状态")
    if status not in {RUNNING, PAUSED, "已取消", "已到期"}:
        raise HostingError("transaction_invalid")
    raw_next = value.get("下次触发时间")
    next_trigger_at = (
        parse_time(
            raw_next,
            "托管计划.下次触发时间",
            nonempty_text,
            HostingError,
            code="transaction_invalid",
        )
        if raw_next
        else None
    )
    raw_remaining = value.get("剩余活动")
    if raw_remaining is None:
        remaining_activities = _activity_counts(activities[current_index:])
    else:
        remaining_activities = {name: 0 for name in activities}
        for raw_name, raw_count in require_mapping(
            raw_remaining, "托管计划.剩余活动"
        ).items():
            name = str(raw_name or "").strip()
            if name not in remaining_activities:
                raise HostingError("transaction_invalid")
            remaining_activities[name] = nonnegative_int(
                raw_count, f"托管计划.剩余活动.{name}"
            )
    batch_activity = str(value.get("当前批活动") or "").strip()
    if batch_activity and batch_activity not in activities:
        raise HostingError("transaction_invalid")
    previous_activity = str(value.get("上一批活动") or "").strip()
    return HostingSession(
        session_id=nonempty_text(value.get("托管编号"), "托管计划.托管编号"),
        mode=_mode(value.get("同行类型")),
        leader_user_id=nonempty_text(value.get("托管领队"), "托管计划.托管领队"),
        participant_user_ids=_strings(value.get("参与用户"), "托管计划.参与用户"),
        action_group_id=_group_id(value),
        activities=activities,
        current_index=current_index,
        phase=phase,
        next_trigger_at=next_trigger_at,
        expires_at=parse_time(
            value.get("到期时间"),
            "托管计划.到期时间",
            nonempty_text,
            HostingError,
            code="transaction_invalid",
        ),
        cycle_count=nonnegative_int(value.get("完成循环"), "托管计划.完成循环"),
        execution_count=nonnegative_int(value.get("执行次数"), "托管计划.执行次数"),
        batch_units=nonnegative_int(
            value.get("当前批单位", 0), "托管计划.当前批单位"
        ),
        batch_activity=batch_activity,
        previous_activity=previous_activity,
        remaining_activities=remaining_activities,
        status=status,
        last_error=str(value.get("最近错误") or "").strip(),
        last_message=str(value.get("最近提示") or "").strip(),
    )


def _string_mapping(value: object, label: str) -> dict[str, str]:
    raw = require_mapping(value, label)
    result = {str(key): str(item or "").strip() for key, item in raw.items()}
    if any(not key or not item for key, item in result.items()):
        raise JsonDataError(f"{label }不能包含空键或空值")
    return result


def _strings(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是字符串数组")
    result = tuple(str(item or "").strip() for item in value)
    if not result or any(not item for item in result):
        raise JsonDataError(f"{label }不能包含空值")
    return result


def _mode(value: object) -> str:
    result = nonempty_text(value, "托管计划.同行类型")
    if result not in {"personal", "team", "sect"}:
        raise HostingError("transaction_invalid")
    return result


def _group_id(value: Mapping[str, object]) -> str:
    action_group_id = value["同行编号"]
    if not isinstance(action_group_id, str) or (value["同行类型"] != "personal" and not action_group_id):
        raise HostingError("transaction_invalid")
    return action_group_id


def _clean_error(value: object) -> str:
    return " ".join(str(value or "").split())[:240]


__all__ = ["HostingService"]
