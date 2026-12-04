"""由 JSON 驱动的玩家多类型状态服务。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from plugins.xiuxian.game.core.data import (
    ContractSet,
    JsonDataService,
    base_resource_names,
    materialize,
    require_mapping,
    strict_text,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    DatabaseMutation,
    IdempotencyConflictError,
    StateConflictError,
    StateAddress,
    StateMutation,
    StateSnapshot,
    TransactionCommand,
)

from ..service_base import InitializedService
from .contracts import (
    PlayerStateCharacterMissingError,
    PlayerStateConflictError,
    PlayerStateRuleError,
    PlayerStateServiceStatus,
    PlayerStateSnapshot,
    PublicPlayerState,
    StateContextUpdateCommand,
    StateGuardFailure,
    StateGuardFailureKind,
    StateGuardResult,
    StateSlot,
    StateTransitionCommand,
    StateTransitionPlan,
    StateTransitionResult,
)

STATE_TYPE = "player_state"
STATE_KEY = "main"
CHARACTER_STATE_TYPE = "character"
CHARACTER_STATE_KEY = "main"
STATE_TYPES = ("行为", "队伍", "控制")
STATE_FILES = {
    "行为": "行为状态",
    "队伍": "队伍状态",
    "控制": "控制状态",
}
CHARACTER_REQUIREMENTS = frozenset({"不限", "未创建", "已创建"})


class PlayerStateService(InitializedService):
    """解释状态定义、检查守卫并原子更新三槽快照。"""

    def __init__(self, data: JsonDataService, database: DatabaseService) -> None:
        super().__init__(
            "玩家状态核心微服务尚未初始化",
            "玩家状态核心微服务已经初始化",
        )
        self._data = data
        self._database = database
        self._initial_states: Mapping[str, str] = MappingProxyType({})
        self._states: Mapping[str, Mapping[str, Mapping[str, Any]]] = MappingProxyType(
            {}
        )
        self._state_types_by_id: Mapping[str, str] = MappingProxyType({})
        self._guard_rules: Mapping[str, Mapping[str, Any]] = MappingProxyType({})
        self._transaction_guards: dict[str, str] = {}
        self._base_resources: frozenset[str] = frozenset()

    def initialize(self) -> PlayerStateServiceStatus:
        self._require_uninitialized()
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据服务必须先于玩家状态服务启动")
        if not self._database.status().initialized:
            raise RuntimeError("核心数据库必须先于玩家状态服务启动")

        documents = self._data.dataset("人物状态规则")
        # 状态按编号实体加载，分组键由实体字段声明。
        state_entities = self._data.entities("人物状态")
        states = {
            state_type: {
                state_id: rule
                for state_id, rule in state_entities.items()
                if str(rule.get("类型") or "") == state_type
            }
            for state_type in STATE_FILES
        }
        contract = ContractSet.from_dataset(
            self._data.dataset("角色字段契约"), "角色/规则/角色字段契约.json"
        )
        for state_type, entries in states.items():
            for state_id, rule in entries.items():
                contract.validate(
                    rule, "人物状态", f"人物状态 {state_type }.{state_id }"
                )
        initial_states = _require_mapping(documents.get("初始状态"), "初始状态.json")
        guard_rules = _index_guard_rules(documents.get("状态守卫"))
        #: 基础资源由 `战斗/定义/资源.json` 声明：状态守卫只能要求基础资源。
        self._base_resources = frozenset(
            base_resource_names(self._data, error=PlayerStateRuleError)
        )
        self._validate_definition(states, initial_states, guard_rules)

        state_types_by_id = {
            state_id: state_type
            for state_type, entries in states.items()
            for state_id in entries
        }
        self._initial_states = MappingProxyType(
            {state_type: str(initial_states[state_type]) for state_type in STATE_TYPES}
        )
        self._states = MappingProxyType(
            {
                state_type: MappingProxyType(
                    {
                        state_id: MappingProxyType(materialize(rule))
                        for state_id, rule in entries.items()
                    }
                )
                for state_type, entries in states.items()
            }
        )
        self._state_types_by_id = MappingProxyType(state_types_by_id)
        self._guard_rules = MappingProxyType(
            {
                name: MappingProxyType(materialize(rule))
                for name, rule in guard_rules.items()
            }
        )
        for name, rule in guard_rules.items():
            for business in _strings(rule["事务类型"], f"状态守卫.{name}.事务类型"):
                if business in self._transaction_guards:
                    raise PlayerStateRuleError(f"事务类型重复声明准入:{business}")
                self._transaction_guards[business] = name
        self._initialized = True
        return self.status()

    def status(self) -> PlayerStateServiceStatus:
        return PlayerStateServiceStatus(
            initialized=self._initialized,
            initial_states=self._initial_states,
            state_count=sum(len(states) for states in self._states.values()),
            guard_rule_count=len(self._guard_rules),
        )

    def state_type(self, state_id: str) -> str:
        """返回一个状态编号所属的状态槽类型。"""

        self._require_initialized()
        normalized = _require_text(state_id, "状态编号")
        try:
            return self._state_types_by_id[normalized]
        except KeyError as exc:
            raise PlayerStateRuleError(f"未知状态编号:{normalized }") from exc

    def initial_mutation(self, game_user_id: str) -> StateMutation:
        """返回创建人物总事务所需的三槽初始快照。"""

        self._require_initialized()
        value = {
            state_type: {"状态编号": state_id, "上下文": {}}
            for state_type, state_id in self._initial_states.items()
        }
        return StateMutation(game_user_id, STATE_TYPE, STATE_KEY, value, 0)

    def validate_guard_rule(self, rule_name: str) -> None:
        """供统一启动契约校验命令引用。"""

        self._require_initialized()
        normalized = _require_text(rule_name, "状态守卫规则")
        if normalized not in self._guard_rules:
            raise PlayerStateRuleError(f"未知状态守卫规则:{normalized }")

    async def current(self, game_user_id: str) -> PlayerStateSnapshot | None:
        self._require_initialized()
        snapshot = await self._database.get(
            StateAddress(game_user_id, STATE_TYPE, STATE_KEY)
        )
        if snapshot is None:
            return None
        slots = self._parse_snapshot(snapshot.value)
        return PlayerStateSnapshot(
            game_user_id=game_user_id,
            states=MappingProxyType(slots),
            version=snapshot.version,
            updated_at=snapshot.updated_at,
        )

    async def behavior_of(self, game_user_id: str, state_id: str) -> StateSlot | None:
        """取玩家当前的「行为」槽，仅当它正属于 `state_id` 点名的那套玩法。

        探险与闭关都要判断「我此刻是不是在跑」，两处都从 `行为` 槽读、再看
        `state_id` 对不对，逻辑一模一样，所以收在这里。
        """

        state = await self.current(game_user_id)
        behavior = state.states.get("行为") if state is not None else None
        if behavior is None or behavior.state_id != state_id:
            return None
        return behavior

    async def session_active(
        self,
        game_user_id: str,
        *,
        state_id: str,
        context_key: str,
        session_id: str,
    ) -> bool:
        """当前行为是否正是这一场会话；不读任何玩法历史。"""

        snapshot = await self.current(game_user_id)
        if snapshot is None:
            return False
        behavior = snapshot.states.get("行为")
        if behavior is None or behavior.state_id != state_id:
            return False
        return str(behavior.context.get(context_key) or "").strip() == session_id

    async def public_many(
        self, user_ids: tuple[str, ...]
    ) -> tuple[PublicPlayerState, ...]:
        """批量返回附近展示所需的公开状态，不执行逐人物读取。"""

        self._require_initialized()
        normalized = _user_ids(user_ids)
        snapshots = await self._database.get_many(
            tuple(
                StateAddress(game_user_id, STATE_TYPE, STATE_KEY)
                for game_user_id in normalized
            )
        )
        by_user = {snapshot.address.game_user_id: snapshot for snapshot in snapshots}
        result: list[PublicPlayerState] = []
        for game_user_id in normalized:
            snapshot = by_user.get(game_user_id)
            if snapshot is None:
                continue
            slots = self._parse_snapshot(snapshot.value)
            behavior = slots["行为"]
            appears = bool(self._states["行为"][behavior.state_id]["附近出现"])
            names = tuple(
                slot.name
                for state_type, slot in slots.items()
                if bool(self._states[state_type][slot.state_id]["附近公开"])
            )
            result.append(PublicPlayerState(game_user_id, appears, names))
        return tuple(result)

    async def current_many(
        self, user_ids: tuple[str, ...]
    ) -> tuple[PlayerStateSnapshot, ...]:
        """批量返回通用三槽快照，不解释任何玩法上下文。"""

        self._require_initialized()
        normalized = _user_ids(user_ids)
        snapshots = await self._database.get_many(
            tuple(
                StateAddress(game_user_id, STATE_TYPE, STATE_KEY)
                for game_user_id in normalized
            )
        )
        return self.parse_records(snapshots)

    def parse_records(self, snapshots: tuple[StateSnapshot, ...]) -> tuple[PlayerStateSnapshot, ...]:
        return tuple(
            PlayerStateSnapshot(
                snapshot.address.game_user_id,
                MappingProxyType(self._parse_snapshot(snapshot.value)),
                snapshot.version,
                snapshot.updated_at,
            )
            for snapshot in snapshots
        )

    async def plan_context_update(
        self, command: StateContextUpdateCommand
    ) -> StateTransitionPlan:
        """保持状态编号不变，只更新一个状态槽的业务上下文。"""

        self._require_initialized()
        state_type = _state_type(command.state_type)
        expected_state_id = _require_text(command.expected_state_id, "预期状态编号")
        if self._state_types_by_id.get(expected_state_id) != state_type:
            raise PlayerStateRuleError(
                f"{state_type }不存在状态编号:{expected_state_id }"
            )
        snapshot = await self.current(command.game_user_id)
        if snapshot is None:
            raise PlayerStateCharacterMissingError("尚未创建人物")
        current_slot = snapshot.states[state_type]
        if current_slot.state_id != expected_state_id:
            raise PlayerStateConflictError(
                f"{state_type }状态已经从{self ._states [state_type ][expected_state_id ]['名称']}"
                f"变为{current_slot .name }"
            )
        value = self._snapshot_value(snapshot)
        value[state_type] = {
            "状态编号": current_slot.state_id,
            "上下文": materialize(_require_mapping(command.context, "玩家状态上下文")),
        }
        expected_version = (
            snapshot.version
            if command.expected_version is None
            else command.expected_version
        )
        return StateTransitionPlan(
            game_user_id=command.game_user_id,
            state_type=state_type,
            previous_state_id=current_slot.state_id,
            current_state_id=current_slot.state_id,
            mutation=StateMutation(
                command.game_user_id,
                STATE_TYPE,
                STATE_KEY,
                value,
                expected_version,
            ),
        )

    def validate_transaction(self, command: TransactionCommand, read) -> None:
        """在存档写锁内复用同一准入规则，原请求回放在调用前已经返回。"""
        rule_name = self._transaction_guards.get(command.business_type)
        if rule_name is None:
            return
        rule = self._guard_rule(rule_name)
        character = read(StateAddress(command.game_user_id, CHARACTER_STATE_TYPE, CHARACTER_STATE_KEY))
        snapshot = read(StateAddress(command.game_user_id, STATE_TYPE, STATE_KEY))
        decision = self._decide(command.game_user_id, rule, character, snapshot)
        if not decision.allowed:
            raise StateConflictError(decision.reason)

    async def authorize(self, game_user_id: str, rule_name: str) -> StateGuardResult:
        """按人物是否存在及三个状态槽的组合规则判断命令准入。"""

        self._require_initialized()
        rule = self._guard_rule(rule_name)
        if _rule_needs_reading(rule):
            character = await self._database.get(
                StateAddress(game_user_id, CHARACTER_STATE_TYPE, CHARACTER_STATE_KEY)
            )
            snapshot = await self._database.get(
                StateAddress(game_user_id, STATE_TYPE, STATE_KEY)
            )
        else:
            character, snapshot = None, None
        return self._decide(game_user_id, rule, character, snapshot)

    async def plan_guard(
        self, game_user_id: str, rule_name: str
    ) -> tuple[StateMutation, ...]:
        """校验既有人物守卫，并让业务事务同时验证人物与状态版本。"""
        self._require_initialized()
        rule = self._guard_rule(rule_name)
        if not _rule_needs_reading(rule):
            return ()
        addresses = tuple(
            StateAddress(game_user_id, kind, "main")
            for kind in (CHARACTER_STATE_TYPE, STATE_TYPE)
        )
        records = {
            row.address.state_type: row
            for row in await self._database.get_many(addresses)
        }
        decision = self._decide(
            game_user_id,
            rule,
            records.get(CHARACTER_STATE_TYPE),
            records.get(STATE_TYPE),
        )
        if not decision.allowed:
            raise PlayerStateConflictError(decision.reason)
        if len(records) != 2:
            raise PlayerStateCharacterMissingError("守卫事务计划只适用于已创建人物")
        return tuple(
            StateMutation(
                game_user_id,
                row.address.state_type,
                row.address.state_key,
                row.value,
                row.version,
                check_only=True,
            )
            for row in records.values()
        )

    @staticmethod
    def merge_guard(guards: Sequence[StateMutation], operations: Sequence[DatabaseMutation]) -> tuple[DatabaseMutation, ...]:
        """同地址业务写入代替同值守卫，但必须源于同一版本。"""
        writes = {(operation.game_user_id, operation.state_type, operation.state_key): operation
                    for operation in operations if isinstance(operation, StateMutation)}
        if len(writes) != sum(isinstance(operation, StateMutation) for operation in operations):
            raise PlayerStateConflictError("业务操作包含重复状态地址")
        result = list(operations)
        for guard in guards:
            key = (guard.game_user_id, guard.state_type, guard.state_key)
            operation = writes.get(key)
            if operation is None:
                result.append(guard)
            elif operation.expected_version != guard.expected_version:
                raise PlayerStateConflictError("人物或准入状态已经变化,请重试")
        return tuple(result)

    async def authorize_many(
        self, user_ids: tuple[str, ...], rule_name: str
    ) -> tuple[StateGuardResult, ...]:
        """批量判准入：一次读齐人物与状态，再**按输入顺序**逐人判。

        与「逐个 `authorize` 的循环」等价：遇第一个不通过的就停（它后面的既不读也不判，
        所以谁先被报出来、报什么，与逐个判一致）；全员通过时返回的成绩单与输入一一对应。
        """

        self._require_initialized()
        rule = self._guard_rule(rule_name)
        normalized = tuple(_require_text(value, "game_user_id") for value in user_ids)
        if not normalized or not _rule_needs_reading(rule):
            return tuple(StateGuardResult(True) for _ in normalized)

        addresses = tuple(
            StateAddress(game_user_id, state_type, state_key)
            for game_user_id in dict.fromkeys(normalized)
            for state_type, state_key in (
                (CHARACTER_STATE_TYPE, CHARACTER_STATE_KEY),
                (STATE_TYPE, STATE_KEY),
            )
        )
        loaded = {
            (snapshot.address.game_user_id, snapshot.address.state_type): snapshot
            for snapshot in await self._database.get_many(addresses)
        }
        results: list[StateGuardResult] = []
        for game_user_id in normalized:
            result = self._decide(
                game_user_id,
                rule,
                loaded.get((game_user_id, CHARACTER_STATE_TYPE)),
                loaded.get((game_user_id, STATE_TYPE)),
            )
            results.append(result)
            if not result.allowed:
                break
        return tuple(results)

    def _guard_rule(self, rule_name: str) -> Mapping[str, Any]:
        """按名字取守卫规则；登记表就是以 `名称` 为键，所以 `rule["名称"]` 与入参同名。"""

        normalized_rule = _require_text(rule_name, "状态守卫规则")
        rule = self._guard_rules.get(normalized_rule)
        if rule is None:
            raise PlayerStateRuleError(f"未知状态守卫规则:{normalized_rule }")
        return rule

    def _decide(
        self,
        game_user_id: str,
        rule: Mapping[str, Any],
        character: StateSnapshot | None,
        snapshot: StateSnapshot | None,
    ) -> StateGuardResult:
        """按已经读到的两个存档行判断一个人是否准入。

        读取顺序与逐个 `authorize` 一致：先解释状态快照（坏存档当场抛），再看两个快照
        是否成对，最后才按人物要求与三槽/资源要求判。
        """

        character_requirement = str(rule["人物要求"])
        state_requirements = _require_mapping(
            rule["状态要求"], f"状态守卫.{rule ['名称']}.状态要求"
        )
        resource_requirements = _require_mapping(
            rule.get("资源要求", {}), f"状态守卫.{rule ['名称']}.资源要求"
        )
        if (
            character_requirement == "不限"
            and not state_requirements
            and not resource_requirements
        ):
            return StateGuardResult(True)

        states = self._parse_snapshot(snapshot.value) if snapshot is not None else None
        if (character is None) != (snapshot is None):
            raise PlayerStateRuleError("人物与玩家状态快照不完整,请联系管理者处理")

        if character_requirement == "未创建":
            if character is None:
                return StateGuardResult(True)
            return StateGuardResult(False, (StateGuardFailure(StateGuardFailureKind.CHARACTER_EXISTS),))
        if character_requirement == "已创建" and character is None:
            return StateGuardResult(False, (StateGuardFailure(StateGuardFailureKind.CHARACTER_MISSING),))
        if states is None:
            return StateGuardResult(True)

        current_names = MappingProxyType(
            {state_type: slot.name for state_type, slot in states.items()}
        )
        failures: list[StateGuardFailure] = []
        for state_type, raw_allowed in state_requirements.items():
            allowed = _strings(raw_allowed, f"状态守卫.{rule ['名称']}.{state_type }")
            current_slot = states[state_type]
            if current_slot.state_id in allowed:
                continue
            allowed_names = tuple(
                self._states[state_type][state_id]["名称"] for state_id in allowed
            )
            failures.append(
                self._state_guard_failure(
                    game_user_id,
                    state_type,
                    current_slot,
                    allowed_names,
                )
            )
        if character is not None:
            resources = _require_mapping(character.value.get("资源", {}), "人物.资源")
            for resource_name, raw_requirement in resource_requirements.items():
                requirement = _require_mapping(
                    raw_requirement,
                    f"状态守卫.{rule ['名称']}.资源要求.{resource_name }",
                )
                threshold = _nonnegative_number(
                    requirement.get("大于"),
                    f"状态守卫.{rule ['名称']}.资源要求.{resource_name }.大于",
                )
                current = _nonnegative_number(
                    resources.get(resource_name), f"人物.资源.{resource_name }"
                )
                if current <= threshold:
                    kind = StateGuardFailureKind.LIFE if resource_name == "血气" else StateGuardFailureKind.RESOURCE
                    failures.append(StateGuardFailure(kind, name=resource_name))
        if failures:
            return StateGuardResult(False, tuple(failures), current_names)
        return StateGuardResult(True, current_states=current_names)

    def _state_guard_failure(
        self,
        game_user_id: str,
        state_type: str,
        slot: StateSlot,
        allowed_names: tuple[str, ...],
    ) -> StateGuardFailure:
        activity = self._states[state_type][slot.state_id].get("活动提示")
        if state_type != "行为" or not isinstance(activity, Mapping):
            return StateGuardFailure(
                StateGuardFailureKind.STATE, name=state_type, current_state=slot.name,
                allowed_states=allowed_names,
            )
        activity_name = str(activity.get("活动") or "").strip()
        progress_command = str(activity.get("进度命令") or "").strip()
        owner = str(slot.context.get("发起者") or "").strip()
        participant_count = slot.context.get("参与人数", 1)
        grouped = (
            isinstance(participant_count, int)
            and not isinstance(participant_count, bool)
            and participant_count > 1
        )
        following = bool(owner and owner != game_user_id)
        return StateGuardFailure(
            StateGuardFailureKind.ACTIVITY,
            activity=activity_name,
            progress_command=progress_command,
            following=following,
            leading=grouped and not following,
        )

    async def _transition_replay(self, user, request, *, action, state_type, target=None, context=None):
        committed = await self._database.committed_transaction(user, request)
        if committed is None:
            return None
        payload = committed.payload
        if (committed.receipt.business_type != f"玩家状态:{state_type}变更"
                or payload.get("操作") != action or payload.get("状态类型") != state_type
                or (target is not None and payload.get("后状态") != target)
                or (context is not None and materialize(payload.get("请求上下文")) != materialize(context))):
            raise PlayerStateConflictError("请求编号已经用于不同状态操作")
        return StateTransitionResult(user, payload["状态类型"], payload["前状态"],
                                     payload["后状态"], int(payload["结果版本"]), True)

    async def transition(self, command: StateTransitionCommand, *, action: str = "转换") -> StateTransitionResult:
        """校验并提交状态槽变化；版本只用于并发守卫，逻辑意图由操作、目标和上下文组成。"""
        replay = await self._transition_replay(command.game_user_id, command.request_id,
            action=action, state_type=command.state_type, target=command.target_state_id, context=command.context)
        if replay is not None:
            return replay
        try:
            plan = await self.plan_transition(command)
            receipt = await self._database.commit(TransactionCommand(
                command.game_user_id, command.request_id, f"玩家状态:{plan.state_type}变更", (plan.mutation,),
                {"操作": action, "状态类型": plan.state_type, "前状态": plan.previous_state_id,
                 "后状态": plan.current_state_id, "请求上下文": dict(command.context),
                 "结果版本": plan.mutation.expected_version + 1}))
        except (StateConflictError, IdempotencyConflictError, PlayerStateConflictError):
            replay = await self._transition_replay(command.game_user_id, command.request_id,
                action=action, state_type=command.state_type, target=command.target_state_id, context=command.context)
            if replay is not None:
                return replay
            raise
        return StateTransitionResult(command.game_user_id, plan.state_type,
            plan.previous_state_id, plan.current_state_id, plan.mutation.expected_version + 1, receipt.replayed)

    async def plan_transition(
        self,
        command: StateTransitionCommand,
        *,
        snapshot: PlayerStateSnapshot | None = None,
    ) -> StateTransitionPlan:
        """规划状态转换。

        调用方可传入本次读取的 current/current_many 三槽快照；仅在人物匹配时复用，否则重新读取。
        """

        self._require_initialized()
        state_type = _state_type(command.state_type)
        target_state_id = _require_text(command.target_state_id, "目标状态编号")
        if self._state_types_by_id.get(target_state_id) != state_type:
            raise PlayerStateRuleError(
                f"{state_type }不存在状态编号:{target_state_id }"
            )
        if snapshot is None or snapshot.game_user_id != command.game_user_id:
            snapshot = await self.current(command.game_user_id)
        if snapshot is None:
            raise PlayerStateCharacterMissingError("尚未创建人物")
        current_slot = snapshot.states[state_type]
        if target_state_id == current_slot.state_id:
            raise PlayerStateConflictError(f"人物已经处于{current_slot .name }")
        allowed = _strings(
            self._states[state_type][current_slot.state_id].get("可转入"),
            f"{current_slot .name }.可转入",
        )
        if target_state_id not in allowed:
            target_name = str(self._states[state_type][target_state_id]["名称"])
            raise PlayerStateConflictError(
                f"{state_type }状态不能从{current_slot .name }转为{target_name }"
            )

        expected = (
            snapshot.version
            if command.expected_version is None
            else command.expected_version
        )
        value = self._snapshot_value(snapshot)
        value[state_type] = {
            "状态编号": target_state_id,
            "上下文": materialize(_require_mapping(command.context, "玩家状态上下文")),
        }
        return StateTransitionPlan(
            game_user_id=command.game_user_id,
            state_type=state_type,
            previous_state_id=current_slot.state_id,
            current_state_id=target_state_id,
            mutation=StateMutation(
                command.game_user_id,
                STATE_TYPE,
                STATE_KEY,
                value,
                expected,
            ),
        )

    async def plan_finish_behavior(
        self,
        game_user_id: str,
        *,
        expected_version: int | None = None,
        snapshot: PlayerStateSnapshot | None = None,
    ) -> StateTransitionPlan:
        """按当前行为的结束目标只生成状态变更。

        `snapshot` 同 `plan_transition`：刚读过的三槽快照可以传进来，省掉重复读取。
        """

        if snapshot is None:
            snapshot = await self.current(game_user_id)
        if snapshot is None:
            raise PlayerStateCharacterMissingError("尚未创建人物")
        current = snapshot.states["行为"]
        target = self._states["行为"][current.state_id].get("结束后")
        if target is None:
            raise PlayerStateConflictError(f"当前行为{current .name }不能结束")
        return await self.plan_transition(
            StateTransitionCommand(
                game_user_id=game_user_id,
                request_id="plan-only",
                state_type="行为",
                target_state_id=str(target),
                expected_version=(
                    snapshot.version if expected_version is None else expected_version
                ),
            ),
            snapshot=snapshot,
        )

    async def finish_behavior(
        self,
        game_user_id: str,
        request_id: str,
        *,
        expected_version: int | None = None,
        action: str = "结束",
    ) -> StateTransitionResult:
        """按行为状态定义的结束目标完成当前行为。"""

        replay = await self._transition_replay(game_user_id, request_id, action=action, state_type="行为")
        if replay is not None:
            return replay
        snapshot = await self.current(game_user_id)
        if snapshot is None:
            raise PlayerStateCharacterMissingError("尚未创建人物")
        current = snapshot.states["行为"]
        target = self._states["行为"][current.state_id].get("结束后")
        if target is None:
            raise PlayerStateConflictError(f"当前行为{current .name }不能结束")
        return await self.transition(
            StateTransitionCommand(
                game_user_id=game_user_id,
                request_id=request_id,
                state_type="行为",
                target_state_id=str(target),
                expected_version=(
                    snapshot.version if expected_version is None else expected_version
                ),
            ), action=action
        )

    async def interrupt_behavior(
        self,
        game_user_id: str,
        request_id: str,
        *,
        expected_version: int | None = None,
    ) -> StateTransitionResult:
        """仅在 JSON 允许时中断当前行为。"""

        replay = await self._transition_replay(game_user_id, request_id, action="中断", state_type="行为")
        if replay is not None:
            return replay
        snapshot = await self.current(game_user_id)
        if snapshot is None:
            raise PlayerStateCharacterMissingError("尚未创建人物")
        current = snapshot.states["行为"]
        if not bool(self._states["行为"][current.state_id].get("可中断")):
            raise PlayerStateConflictError(f"当前行为{current .name }不能中断")
        return await self.finish_behavior(
            game_user_id,
            request_id,
            action="中断",
            expected_version=(
                snapshot.version if expected_version is None else expected_version
            ),
        )

    def _validate_definition(
        self,
        states: Mapping[str, Mapping[str, Mapping[str, Any]]],
        initial_states: Mapping[str, object],
        guard_rules: Mapping[str, Mapping[str, Any]],
    ) -> None:
        if set(states) != set(STATE_TYPES) or set(initial_states) != set(STATE_TYPES):
            raise PlayerStateRuleError("玩家状态必须完整定义行为,队伍和控制三种类型")

        seen_ids: set[str] = set()
        for state_type, entries in states.items():
            if not entries:
                raise PlayerStateRuleError(f"{state_type }状态不能为空")
            overlap = seen_ids & set(entries)
            if overlap:
                raise PlayerStateRuleError(
                    f"人物状态编号重复:{','.join (sorted (overlap ))}"
                )
            seen_ids.update(entries)
            names: set[str] = set()
            for state_id, state in entries.items():
                name = _require_text(
                    state.get("名称"), f"{state_type }.{state_id }.名称"
                )
                if name in names:
                    raise PlayerStateRuleError(f"{state_type }状态名称重复:{name }")
                names.add(name)
                transitions = _strings(state.get("可转入"), f"{name }.可转入")
                unknown = set(transitions) - set(entries)
                if unknown:
                    raise PlayerStateRuleError(
                        f"{name }.可转入包含其他类型或未知状态:{','.join (sorted (unknown ))}"
                    )
                if state_type == "行为":
                    ending = state.get("结束后")
                    if ending is not None and str(ending) not in entries:
                        raise PlayerStateRuleError(f"{name }.结束后不是行为状态")
                    if not isinstance(state.get("可中断"), bool):
                        raise PlayerStateRuleError(f"{name }.可中断必须是布尔值")
                    if not isinstance(state.get("附近出现"), bool):
                        raise PlayerStateRuleError(f"{name }.附近出现必须是布尔值")
                    activity = state.get("活动提示")
                    if activity is not None:
                        activity_rule = _require_mapping(activity, f"{name }.活动提示")
                        if set(activity_rule) != {"活动", "进度命令"}:
                            raise PlayerStateRuleError(
                                f"{name }.活动提示必须只包含活动和进度命令"
                            )
                        _require_text(
                            activity_rule.get("活动"), f"{name }.活动提示.活动"
                        )
                        _require_text(
                            activity_rule.get("进度命令"),
                            f"{name }.活动提示.进度命令",
                        )
                if not isinstance(state.get("附近公开"), bool):
                    raise PlayerStateRuleError(f"{name }.附近公开必须是布尔值")

            initial = str(initial_states[state_type])
            if initial not in entries:
                raise PlayerStateRuleError(f"{state_type }初始状态不存在:{initial }")

        for name, rule in guard_rules.items():
            unknown_fields = set(rule) - {"名称", "人物要求", "状态要求", "资源要求", "事务类型"}
            if unknown_fields:
                raise PlayerStateRuleError(
                    f"状态守卫{name }包含未知字段:{','.join (sorted (unknown_fields ))}"
                )
            requirement = _require_text(
                rule.get("人物要求"), f"状态守卫.{name }.人物要求"
            )
            if requirement not in CHARACTER_REQUIREMENTS:
                raise PlayerStateRuleError(
                    f"状态守卫{name }使用未知人物要求:{requirement }"
                )
            requirements = _require_mapping(
                rule.get("状态要求"), f"状态守卫.{name }.状态要求"
            )
            if requirement == "未创建" and requirements:
                raise PlayerStateRuleError(
                    f"状态守卫{name }不能要求未创建人物同时具有状态"
                )
            for state_type, raw_allowed in requirements.items():
                normalized_type = _state_type(state_type)
                allowed = _strings(raw_allowed, f"状态守卫.{name }.{normalized_type }")
                if not allowed:
                    raise PlayerStateRuleError(
                        f"状态守卫{name }.{normalized_type }不能为空"
                    )
                unknown = set(allowed) - set(states[normalized_type])
                if unknown:
                    raise PlayerStateRuleError(
                        f"状态守卫{name }.{normalized_type }包含未知状态:{','.join (sorted (unknown ))}"
                    )
            resources = _require_mapping(
                rule.get("资源要求", {}), f"状态守卫.{name }.资源要求"
            )
            for resource_name, raw_requirement in resources.items():
                if resource_name not in self._base_resources:
                    raise PlayerStateRuleError(
                        f"状态守卫{name }使用未知人物资源:{resource_name }"
                    )
                resource_rule = _require_mapping(
                    raw_requirement, f"状态守卫.{name }.资源要求.{resource_name }"
                )
                if set(resource_rule) != {"大于"}:
                    raise PlayerStateRuleError(
                        f"状态守卫{name }.{resource_name }必须只定义大于"
                    )
                _nonnegative_number(
                    resource_rule.get("大于"),
                    f"状态守卫.{name }.资源要求.{resource_name }.大于",
                )

    def _parse_snapshot(self, value: Mapping[str, Any]) -> dict[str, StateSlot]:
        if set(value) != set(STATE_TYPES):
            raise PlayerStateRuleError("数据库玩家状态必须完整包含行为,队伍和控制")
        result: dict[str, StateSlot] = {}
        for state_type in STATE_TYPES:
            raw_slot = _require_mapping(value[state_type], f"玩家状态.{state_type }")
            state_id = _require_text(
                raw_slot.get("状态编号"), f"玩家状态.{state_type }.状态编号"
            )
            if self._state_types_by_id.get(state_id) != state_type:
                raise PlayerStateRuleError(
                    f"数据库中的{state_type }状态未定义:{state_id }"
                )
            context = materialize(
                _require_mapping(
                    raw_slot.get("上下文", {}), f"玩家状态.{state_type }.上下文"
                )
            )
            result[state_type] = StateSlot(
                state_type=state_type,
                state_id=state_id,
                name=str(self._states[state_type][state_id]["名称"]),
                context=MappingProxyType(context),
            )
        return result

    @staticmethod
    def _snapshot_value(snapshot: PlayerStateSnapshot) -> dict[str, Any]:
        return {
            state_type: {
                "状态编号": slot.state_id,
                "上下文": materialize(slot.context),
            }
            for state_type, slot in snapshot.states.items()
        }


def _rule_needs_reading(rule: Mapping[str, Any]) -> bool:
    """这条守卫是否要看盘：什么都不要求时（不限 + 无状态 + 无资源）当场就过。"""

    return not (
        str(rule["人物要求"]) == "不限"
        and not rule["状态要求"]
        and not rule.get("资源要求", {})
    )


def _index_states(value: object, label: str) -> dict[str, Mapping[str, Any]]:
    rows = _dictionary_list(value, label)
    result: dict[str, Mapping[str, Any]] = {}
    for index, row in enumerate(rows):
        state_id = _require_text(row.get("编号"), f"{label }[{index }].编号")
        if state_id in result:
            raise PlayerStateRuleError(f"{label }存在重复编号:{state_id }")
        result[state_id] = row
    return result


def _index_guard_rules(value: object) -> dict[str, Mapping[str, Any]]:
    rows = _dictionary_list(value, "状态守卫.json")
    result: dict[str, Mapping[str, Any]] = {}
    for index, row in enumerate(rows):
        name = _require_text(row.get("名称"), f"状态守卫.json[{index }].名称")
        if name in result:
            raise PlayerStateRuleError(f"状态守卫名称重复:{name }")
        result[name] = row
    return result


def _dictionary_list(value: object, label: str) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise PlayerStateRuleError(f"{label }必须是字典列表")
    rows = tuple(value)
    if not rows or any(not isinstance(row, Mapping) for row in rows):
        raise PlayerStateRuleError(f"{label }必须是非空字典列表")
    return rows


def _require_mapping(value: object, label: str) -> Mapping[str, Any]:
    return require_mapping(value, label, error=PlayerStateRuleError)


def _require_text(value: object, label: str) -> str:
    return strict_text(value, label, error=PlayerStateRuleError)


def _nonnegative_number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PlayerStateRuleError(f"{label }必须是非负数")
    result = float(value)
    if result < 0:
        raise PlayerStateRuleError(f"{label }必须是非负数")
    return result


def _strings(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise PlayerStateRuleError(f"{label }必须是字符串数组")
    result = tuple(_require_text(item, label) for item in value)
    if len(result) != len(set(result)):
        raise PlayerStateRuleError(f"{label }不能包含重复值")
    return result


def _state_type(value: object) -> str:
    normalized = _require_text(value, "状态类型")
    if normalized not in STATE_TYPES:
        raise PlayerStateRuleError(f"未知状态类型:{normalized }")
    return normalized


def _user_ids(values: tuple[str, ...]) -> tuple[str, ...]:
    normalized = tuple(_require_text(value, "game_user_id") for value in values)
    if len(normalized) != len(set(normalized)):
        raise ValueError("user_id不能重复")
    return normalized


__all__ = ["STATE_KEY", "STATE_TYPE", "PlayerStateService"]
