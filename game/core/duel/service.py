from __future__ import annotations

from collections.abc import Sequence, Mapping
from game.core.database import (
    DatabaseMutation,
    DatabaseService,
    IdempotencyConflictError,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)

from game.core.combat import (
    CombatantSpec,
    CombatFieldSpec,
    CombatFormationSpec,
    CombatGroupSpec,
    CombatReportSpec,
    CombatRequest,
    CombatService,
)

import asyncio
import hashlib
import json
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from game.core.database.battle_report import BattleReportSink

from game.core.action_group import ActionGroupError, ActionGroupService
from game.core.character import CharacterService
from game.core.companion import CompanionService
from game.core.data import (
    JsonDataError,
    JsonDataService,
    materialize,
    nonempty_text,
    positive_int,
)
from game.core.player_state import PlayerStateService
from game.core.formation import FormationService

from .contracts import DuelChallenge, DuelError, DuelResult, DuelStartCommand

CHALLENGE_STATE = "duel_challenge"
OUTGOING_STATE = "duel_outgoing"


class DuelService:

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        character: CharacterService,
        companion: CompanionService,
        player_state: PlayerStateService,
        action_group: ActionGroupService,
        formation: FormationService,
        combat: CombatService,
        battle_reports: BattleReportSink | None = None,
    ) -> None:
        self._data = data
        self._database = database
        self._character = character
        self._companion = companion
        self._player_state = player_state
        self._action_group = action_group
        self._formation = formation
        self._combat = combat
        self._battle_reports = battle_reports
        self._initialized = False
        self._rules: Mapping[str, object] = {}

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("切磋核心已经初始化")
        rules = self._data.dataset("玩法规则").get("切磋")
        if not isinstance(rules, Mapping):
            raise JsonDataError("玩法/切磋/规则/切磋.json 必须是对象")
        self._rules = dict(rules)
        _require_positive_int(self._rules.get("有效秒数"), "切磋.有效秒数")
        _require_positive_int(self._rules.get("战斗行动上限"), "切磋.战斗行动上限")
        self._initialized = True

    async def resolve_target(self, game_user_id: str, query: str) -> str:
        query = _require_text(query, "切磋目标")
        own = await self._character.public_profiles((game_user_id,))
        if query == game_user_id or (own and query == own[0].name):
            raise DuelError("不能和自己切磋")
        target = await self._character.find_by_name(query)
        if target is None:
            raise DuelError("没有找到这个玩家")
        return target

    async def start(self, command: DuelStartCommand) -> DuelChallenge:
        self._require_initialized()
        game_user_id = _require_text(command.game_user_id, "发起者")
        target = _require_text(command.target_user_id, "目标")
        request_id = _require_text(command.request_id, "请求编号")
        if game_user_id == target:
            raise DuelError("不能与自己切磋")
        committed = await self._database.committed_transaction(game_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "发起切磋":
                raise DuelError("请求编号已经用于其他操作")
            payload = committed.payload
            value = payload.get("邀约") if isinstance(payload, Mapping) else None
            if not isinstance(value, Mapping):
                raise DuelError("切磋回执格式不正确")
            if str(value.get("目标") or "") != target:
                raise DuelError("请求编号已经用于其他切磋")
            challenge = _challenge(value, replayed=True)
            pending = await self._database.get(
                StateAddress(challenge.target_leader_user_id, CHALLENGE_STATE, "main")
            )
            if (
                pending is None
                or _expired(pending.value)
                or str(pending.value.get("切磋编号") or "") != challenge.challenge_id
            ):
                raise DuelError("这条切磋邀约已经结束，不能重复发起")
            return challenge

        left_group = await self._action_group.resolve(game_user_id)
        participants = left_group.participant_user_ids
        target_group = await self._target_group(target)
        target_leader = target_group.leader_user_id
        target_participants = target_group.participant_user_ids
        guards = await self._group_guards(left_group, target_group)
        await self._validate_participants((*participants, *target_participants))
        if set(participants) & set(target_participants):
            raise DuelError("切磋双方不能包含同一玩家")
        challenge_id = _challenge_id(game_user_id, target, request_id)
        existing = await self._database.get(
            StateAddress(target_leader, CHALLENGE_STATE, "main")
        )
        outgoing = await self._database.get(
            StateAddress(game_user_id, OUTGOING_STATE, "main")
        )
        incoming = await self._database.get(
            StateAddress(game_user_id, CHALLENGE_STATE, "main")
        )
        target_outgoing = await self._database.get(
            StateAddress(target_leader, OUTGOING_STATE, "main")
        )
        if existing is not None and not _expired(existing.value):
            if str(existing.value.get("切磋编号")) == challenge_id:
                return _challenge(existing.value, replayed=True)
            raise DuelError("目标已有待处理的切磋")
        if outgoing is not None and not _expired(outgoing.value):
            raise DuelError("你已有一条待处理的切磋")
        if incoming is not None and not _expired(incoming.value):
            raise DuelError("你已有一条待处理的切磋")
        if target_outgoing is not None and not _expired(target_outgoing.value):
            raise DuelError("目标已有一条待处理的切磋")
        now = _utc(command.created_at or datetime.now(UTC))
        expires_at = now + timedelta(
            seconds=_require_positive_int(self._rules["有效秒数"], "切磋.有效秒数")
        )
        value = {
            "切磋编号": challenge_id,
            "发起者": game_user_id,
            "目标": target,
            "目标领队": target_leader,
            "发起方": list(participants),
            "目标方": list(target_participants),
            "创建时间": now.isoformat(),
            "过期时间": expires_at.isoformat(),
        }
        await self._commit(
            game_user_id,
            request_id,
            "发起切磋",
            (
                *guards,
                StateMutation(game_user_id, CHALLENGE_STATE, "main",
                              incoming.value if incoming else None,
                              incoming.version if incoming else 0, check_only=True),
                StateMutation(target_leader, OUTGOING_STATE, "main",
                              target_outgoing.value if target_outgoing else None,
                              target_outgoing.version if target_outgoing else 0, check_only=True),
                StateMutation(
                    target_leader,
                    CHALLENGE_STATE,
                    "main",
                    value,
                    existing.version if existing else 0,
                ),
                StateMutation(
                    game_user_id,
                    OUTGOING_STATE,
                    "main",
                    value,
                    outgoing.version if outgoing else 0,
                ),
            ),
            payload={"邀约": value},
        )
        return DuelChallenge(
            challenge_id,
            game_user_id,
            target,
            target_leader,
            participants,
            target_participants,
            expires_at,
            False,
        )

    async def accept(self, game_user_id: str, request_id: str) -> DuelResult:
        self._require_initialized()
        acceptor = _require_text(game_user_id, "接受者")
        request = _require_text(request_id, "请求编号")
        if self._battle_reports is None:
            raise RuntimeError("切磋核心缺少非资产战报库")

        committed = await self._database.committed_transaction(acceptor, request)
        if committed is not None:
            if committed.receipt.business_type != "接受切磋":
                raise DuelError("请求编号已经用于其他操作")
            payload = committed.payload
            challenge_id = (
                str(payload.get("切磋编号") or "")
                if isinstance(payload, Mapping)
                else ""
            )
            replayed = self._battle_reports.load(challenge_id)
            if replayed is not None:
                return _result(
                    json.loads(str(getattr(replayed, "report_json", "") or "{}")),
                    replayed=True,
                )
            raise DuelError("切磋已经接受，战报尚未落盘，请稍后查看战报")

        pending = await self._database.get(
            StateAddress(acceptor, CHALLENGE_STATE, "main")
        )
        if pending is None or _expired(pending.value):
            raise DuelError("没有待处理的切磋；若你是队员，请由队长接受或拒绝")
        value = pending.value
        challenge_id = _require_text(value.get("切磋编号"), "切磋编号")
        owner = _require_text(value.get("发起者"), "发起者")
        target = _require_text(value.get("目标"), "目标")
        target_leader = _require_text(value.get("目标领队"), "目标领队")
        if target_leader != acceptor:
            raise DuelError("只有目标队伍的队长或宗主可以接受切磋")
        left_group = await self._action_group.resolve(owner)
        right_group = await self._target_group(acceptor)
        current_left, current_right = left_group.participant_user_ids, right_group.participant_user_ids
        if right_group.leader_user_id != acceptor or target not in current_right:
            raise DuelError("目标名单或领队已经变化，请重新发起切磋")
        users = (*current_left, *current_right)
        await self._validate_participants(users)
        guards = await self._group_guards(left_group, right_group)
        replayed = self._battle_reports.load(challenge_id)
        if replayed is not None:
            stored = json.loads(str(getattr(replayed, "report_json", "") or "{}"))
            if (tuple(stored["发起方"]) != current_left
                    or tuple(stored["目标方"]) != current_right):
                raise DuelError("参战名单已变化，不能复用原模拟，请重新邀约")
        else:
            combatants, groups = await self._combat_side(current_left, challenge_id, "甲方")
            right_combatants, right_groups = await self._combat_side(
                current_right, challenge_id, "乙方"
            )
            left_formations = await self._formation_specs(
                current_left, challenge_id, "甲方"
            )
            right_formations = await self._formation_specs(
                current_right, challenge_id, "乙方"
            )
            result = await self._combat.execute(
                CombatRequest(
                    left_team=tuple(combatants),
                    right_team=tuple(right_combatants),
                    seed=_seed(challenge_id),
                    action_limit=_require_positive_int(
                        self._rules["战斗行动上限"], "切磋.战斗行动上限"
                    ),
                    report=CombatReportSpec(scene="无相境"),
                    field=CombatFieldSpec(
                        environment_id="610001",
                        scene="无相境",
                        origin="秘境",
                    ),
                    left_formations=left_formations,
                    right_formations=right_formations,
                    left_groups=groups,
                    right_groups=right_groups,
                )
            )
            stored = {
                "切磋编号": challenge_id,
                "发起者": owner,
                "目标": target,
                "目标领队": target_leader,
                "发起方": list(current_left),
                "目标方": list(current_right),
                "胜方": result.winner_side or "平局",
                "行动数": result.actions,
                "事件数": len(result.events),
                "战报": materialize(result.report or {}),
                "完成时间": datetime.now(UTC).isoformat(),
            }
            # 先落非资产战报，再提交接受事务；写报失败保留邀约，提交失败可复用本次模拟。
            # 战报是**非资产数据**：只登记进非资产库（按编号分享、到期即清理），不进玩家状态。
            self._battle_reports.save(
                report_id=challenge_id,
                kind="切磋",
                participants=users,
                finished_at=_require_text(stored["完成时间"], "完成时间"),
                finished_timestamp=time.time(),
                report_json=json.dumps(stored, ensure_ascii=False),
            )
        outgoing = await self._database.get(StateAddress(owner, OUTGOING_STATE, "main"))
        await self._commit(
            acceptor,
            request,
            "接受切磋",
            (
                *guards,
                StateMutation(acceptor, CHALLENGE_STATE, "main", None, pending.version),
                StateMutation(
                    owner,
                    OUTGOING_STATE,
                    "main",
                    None,
                    outgoing.version if outgoing else 0,
                ),
            ),
            payload={"切磋编号": challenge_id},
        )
        return _result(stored, replayed=False)

    async def reject(self, game_user_id: str, request_id: str) -> None:
        self._require_initialized()
        leader = _require_text(game_user_id, "拒绝者")
        request = _require_text(request_id, "请求编号")
        committed = await self._database.committed_transaction(leader, request)
        if committed is not None:
            if committed.receipt.business_type != "拒绝切磋":
                raise DuelError("请求编号已经用于其他操作")
            return
        pending = await self._database.get(
            StateAddress(leader, CHALLENGE_STATE, "main")
        )
        if pending is None or _expired(pending.value):
            raise DuelError("没有待处理的切磋；若你是队员，请由队长接受或拒绝")
        value = pending.value
        target_leader = _require_text(value.get("目标领队"), "目标领队")
        if target_leader != leader:
            raise DuelError("只有目标队伍的队长或宗主可以拒绝切磋")
        challenge_id = _require_text(value.get("切磋编号"), "切磋编号")
        owner = _require_text(value.get("发起者"), "发起者")
        outgoing = await self._database.get(StateAddress(owner, OUTGOING_STATE, "main"))
        await self._commit(
            leader,
            request,
            "拒绝切磋",
            (
                StateMutation(leader, CHALLENGE_STATE, "main", None, pending.version),
                StateMutation(
                    owner,
                    OUTGOING_STATE,
                    "main",
                    None,
                    outgoing.version if outgoing else 0,
                ),
            ),
            payload={"切磋编号": challenge_id, "目标": str(value.get("目标") or "")},
        )

    async def withdraw(self, game_user_id: str, request_id: str) -> DuelChallenge:
        self._require_initialized()
        owner = _require_text(game_user_id, "撤回者")
        request = _require_text(request_id, "请求编号")
        committed = await self._database.committed_transaction(owner, request)
        if committed is not None:
            if committed.receipt.business_type != "撤回切磋":
                raise DuelError("请求编号已经用于其他操作")
            payload = committed.payload
            value = payload.get("邀约") if isinstance(payload, Mapping) else None
            if not isinstance(value, Mapping):
                raise DuelError("撤回回执格式不正确")
            return _challenge(value, replayed=True)
        outgoing = await self._database.get(StateAddress(owner, OUTGOING_STATE, "main"))
        if outgoing is None or _expired(outgoing.value):
            raise DuelError("没有可撤回的切磋")
        value = outgoing.value
        challenge_id = _require_text(value.get("切磋编号"), "切磋编号")
        target_leader = _require_text(value.get("目标领队"), "目标领队")
        pending = await self._database.get(
            StateAddress(target_leader, CHALLENGE_STATE, "main")
        )
        if pending is not None and str(pending.value.get("切磋编号")) != challenge_id:
            pending = None
        await self._commit(
            owner,
            request,
            "撤回切磋",
            (
                StateMutation(owner, OUTGOING_STATE, "main", None, outgoing.version),
                StateMutation(
                    target_leader,
                    CHALLENGE_STATE,
                    "main",
                    None,
                    pending.version if pending else 0,
                ),
            ),
            payload={"邀约": value},
        )
        return _challenge(value, replayed=False)

    async def _group_guards(self, *groups):
        try:
            checks = []
            for group in groups:
                checks.extend(await self._action_group.plan_guard(
                    group, "自主空闲或休息且可行动"))
            return tuple(replace(check, check_only=True) for check in checks)
        except ActionGroupError as exc:
            raise DuelError("切磋参与者或准入已经变化") from exc

    async def _action_participants(self, game_user_id: str) -> tuple[str, ...]:
        try:
            return (await self._action_group.resolve(game_user_id)).participant_user_ids
        except ActionGroupError as exc:
            if exc.code == "member_cannot_start":
                raise DuelError("只有队长或宗主可以代表同行编组发起切磋") from exc
            if exc.code == "fellowship_conflict":
                raise DuelError("队伍同行与宗门同行不能同时存在") from exc
            raise DuelError(str(exc)) from exc

    async def _target_group(self, game_user_id: str):
        try:
            return await self._action_group.group_for_user(game_user_id)
        except ActionGroupError as exc:
            raise DuelError(str(exc)) from exc

    async def _target_participants(self, game_user_id: str) -> tuple[str, ...]:
        group = await self._target_group(game_user_id)
        if group.leader_user_id != game_user_id:
            raise DuelError("只有目标队伍的队长或宗主可以接受或拒绝切磋")
        return group.participant_user_ids

    async def _validate_participants(self, users: tuple[str, ...]) -> None:
        if len(users) > 15 or len(set(users)) != len(users):
            raise DuelError("切磋参战玩家数量或名单无效")
        profiles = {
            value.game_user_id: value
            for value in await self._character.public_profiles(users)
        }
        for game_user_id in users:
            guard = await self._player_state.authorize(
                game_user_id, "自主空闲或休息且可行动"
            )
            if not guard.allowed:
                profile = profiles.get(game_user_id)
                raise DuelError(
                    f"{profile .name if profile else '有参与用户'}当前不能切磋：{guard .reason }"
                )

    async def _formation_specs(
        self, users: tuple[str, ...], challenge_id: str, side: str
    ) -> tuple[CombatFormationSpec, ...]:
        specs = []
        for index, game_user_id in enumerate(users, start=1):
            snapshot = await self._formation.snapshot(game_user_id, position=0)
            if snapshot is None:
                continue
            specs.append(
                CombatFormationSpec(
                    formation_id=snapshot.prepared.formation_id,
                    grade=snapshot.prepared.grade_name,
                    position=snapshot.profile.position,
                    materials={
                        key: float(value) for key, value in snapshot.prepared.materials
                    },
                    owner_group=f"切磋:{challenge_id }:{side }:{index :02d}",
                )
            )
        return tuple(specs)

    async def _combat_side(
        self, users: tuple[str, ...], challenge_id: str, side: str
    ) -> tuple[tuple[CombatantSpec, ...], tuple[CombatGroupSpec, ...]]:
        combatants = []
        groups = []
        for index, game_user_id in enumerate(users, start=1):
            combat_group_id = f"切磋:{challenge_id }:{side }:{index :02d}"
            player = replace(
                await self._character.combatant(game_user_id),
                combat_group_id=combat_group_id,
                group_role="主战者",
            )
            members = [player.id]
            combatants.append(player)
            companion = await self._companion.combatant(game_user_id)
            if companion is not None:
                companion = replace(
                    companion, combat_group_id=combat_group_id, group_role="主战者"
                )
                combatants.append(companion)
                members.append(companion.id)
            groups.append(
                CombatGroupSpec(combat_group_id, tuple(members), tuple(members))
            )
        return tuple(combatants), tuple(groups)

    async def _commit(
        self,
        game_user_id: str,
        request_id: str,
        business_type: str,
        operations: Sequence[DatabaseMutation],
        *,
        payload: Mapping[str, object] | None = None,
    ) -> None:
        try:
            await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    request_id,
                    business_type,
                    tuple(operations),
                    dict(payload or {}),
                )
            )
        except StateConflictError as exc:
            raise DuelError("切磋状态已经变化，请重试") from exc
        except IdempotencyConflictError as exc:
            raise DuelError("请求编号已经用于其他操作") from exc

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("切磋核心尚未初始化")


def _challenge_id(game_user_id: str, target: str, request_id: str) -> str:
    return hashlib.sha256(
        f"{game_user_id }\0{target }\0{request_id }".encode()
    ).hexdigest()[:24]


def _seed(value: str) -> int:
    return int.from_bytes(hashlib.sha256(value.encode()).digest()[:8], "big")


def _challenge(value: Mapping[str, object], *, replayed: bool) -> DuelChallenge:
    return DuelChallenge(
        _require_text(value.get("切磋编号"), "切磋编号"),
        _require_text(value.get("发起者"), "发起者"),
        _require_text(value.get("目标"), "目标"),
        _require_text(value.get("目标领队"), "目标领队"),
        tuple(_require_texts(value.get("发起方"), "发起方")),
        tuple(_require_texts(value.get("目标方"), "目标方")),
        _utc(value.get("过期时间")),
        replayed,
    )


def _result(value: Mapping[str, object], *, replayed: bool) -> DuelResult:
    return DuelResult(
        report_id=_require_text(value.get("切磋编号"), "切磋编号"),
        owner=_require_text(value.get("发起者"), "发起者"),
        winner=_require_text(value.get("胜方"), "胜方"),
        user_participants=tuple(_require_texts(value.get("发起方"), "发起方")),
        target_participants=tuple(_require_texts(value.get("目标方"), "目标方")),
        actions=int(value.get("行动数", 0)),
        events=int(value.get("事件数", 0)),
        replayed=replayed,
    )


def _expired(value: Mapping[str, object]) -> bool:
    return _utc(value.get("过期时间")) <= datetime.now(UTC)


def _utc(value: object) -> datetime:
    result = (
        value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
    )
    return (result if result.tzinfo else result.replace(tzinfo=UTC)).astimezone(UTC)


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=DuelError)


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise DuelError(f"{label }不能为空")
    return tuple(_require_text(item, label) for item in value)


def _require_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=DuelError)
