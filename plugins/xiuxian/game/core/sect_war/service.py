"""宗门战核心：管理战书生命周期并调用统一多人战斗核心。"""

from __future__ import annotations

from collections.abc import Sequence, Mapping
import hashlib
import json
from collections import Counter
from dataclasses import asdict, replace
from functools import wraps
from types import MappingProxyType
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from plugins.xiuxian.game.core.combat import (
    CombatantResult,
    CombatantSpec,
    CombatFieldSpec,
    CombatFormationSpec,
    CombatGroupSpec,
    CombatMedicineSpec,
    CombatReportSpec,
    CombatRequest,
    CombatService,
)
from plugins.xiuxian.game.core.database import (
    DatabaseMutation,
    SharedEntityRecord,
    DatabaseService,
    SettlementTransactionPlan,
    SharedEntityMutation,
    StateConflictError,
    StateAddress,
    SharedMemberMutation,
    LocationMutation,
    StateMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.sect import SectMember, SectService
from plugins.xiuxian.game.core.innate_treasure import InnateTreasureService
from plugins.xiuxian.game.core.pagination import page_window
from plugins.xiuxian.game.core.injury import PLAYER_KEY, InjuryService, companion_subject
from plugins.xiuxian.game.core.database import BattleReportSink
from plugins.xiuxian.game.core.activity import (
    ActivityFacts,
    ActivityLifecycle,
    ActivityLifecycleService,
)
from plugins.xiuxian.game.core.asset import AssetService, InventoryAdjustment
from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.companion import CompanionService
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    materialize,
    nonnegative_int,
    positive_int,
    strict_text,
)
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.medicine import MedicineService, RecoveryMedicineStack
from plugins.xiuxian.game.core.player_state import PlayerStateService, StateTransitionCommand, PlayerStateError
from plugins.xiuxian.game.core.formation import FormationError, FormationService
from plugins.xiuxian.game.core.world import WorldService

from ..service_base import InitializedService
from .contracts import SectWarCombatants, SectWarError, SectWarHistoryPage, SectWarStatus, SectWarView
from .failures import (
    ActiveExists, CannotAccept, CannotReject, CannotWithdraw, FollowRequired, FormationMissing, NoActive, NotEnded, BookNotFound, NotMember, NotParticipant, OfficerRequired, ParticipantLimit, SectChanged, TargetInvalid, ActorBusy, RequestConflict,
)

ENTITY_TYPE = "宗门战"
INVITATION_TYPE = "sect_war_invitation"
STATE_TYPE = "sect_war"
_TERMINAL = frozenset({"已结算", "已拒绝", "已撤回", "已过期", "已取消"})


def _replayable(business: str):
    """原请求先回放；并发提交或失败后也只读取该请求的成功事实。"""
    def decorate(method):
        @wraps(method)
        async def run(self, game_user_id, *args, **kwargs):
            request = kwargs.get("request_id", args[-1] if args else "")
            target = kwargs.get("target_name", args[0] if business == "发起宗门战" and args else "")
            spec = {"目标名称": target.strip()} if business == "发起宗门战" else {}
            replay = await self._replay(game_user_id, request, business, spec)
            if replay is not None:
                return replay
            try:
                await method(self, game_user_id, *args, **kwargs)
            except Exception:
                replay = await self._replay(game_user_id, request, business, spec)
                if replay is not None:
                    return replay
                raise
            replay = await self._replay(game_user_id, request, business, spec)
            if replay is None:
                raise SectChanged()
            return replay
        return run
    return decorate


class SectWarService(InitializedService):

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        sect: SectService,
        asset: AssetService,
        world: WorldService,
        location: LocationService,
        character: CharacterService,
        companion: CompanionService,
        player_state: PlayerStateService,
        medicine: MedicineService,
        formation: FormationService,
        combat: CombatService,
        activity: ActivityLifecycleService,
        injury: InjuryService,
        innate_treasure: InnateTreasureService,
        battle_reports: BattleReportSink | None = None,
    ) -> None:
        super().__init__(
            "宗门战核心尚未初始化",
            "宗门战核心已经初始化",
        )
        self._data = data
        self._db = database
        self._sect = sect
        self._asset = asset
        self._world = world
        self._location = location
        self._character = character
        self._companion = companion
        self._state = player_state
        self._medicine = medicine
        self._formation = formation
        self._combat = combat
        self._activity = activity
        self._injury = injury
        self._innate_treasure = innate_treasure
        self._battle_reports = battle_reports
        self._seconds = 0
        self._maximum = 0
        self._actions = 0
        self._challenge_seconds = 0
        self._history_page_size = 0
        self._behavior = ""
        self._guard_rule = ""

    def initialize(self) -> SectWarStatus:
        self._require_uninitialized()
        if not self._innate_treasure.status().initialized:
            raise RuntimeError("先天灵宝核心必须先于宗门战核心启动")
        if not self._activity.status().initialized:
            raise RuntimeError("异步玩法生命周期核心必须先于宗门战核心启动")
        if not self._injury.status().initialized:
            raise RuntimeError("长期伤势核心必须先于宗门战核心启动")
        self._db.register_temporary(
            state_types=(INVITATION_TYPE,),
            business_types=("发起宗门战", "拒绝宗门战", "撤回宗门战", "宗门战过期"),
        )
        rule = require_mapping(
            self._data.dataset("宗门战对局规则").get("宗门战"), "宗门战.json"
        )
        self._guard_rule = strict_text(require_mapping(rule["准入"], "宗门战.准入")["状态守卫"], "宗门战.准入.状态守卫")
        battle = require_mapping(rule.get("战斗"), "宗门战.战斗")
        participants = require_mapping(rule.get("参战"), "宗门战.参战")
        challenge = require_mapping(rule.get("约战"), "宗门战.约战")
        self._challenge_seconds = positive_int(
            challenge.get("有效秒数"), "宗门战.约战.有效秒数"
        )
        self._seconds = positive_int(battle.get("结算秒数"), "宗门战.战斗.结算秒数")
        self._actions = positive_int(
            battle.get("战斗行动上限"), "宗门战.战斗.战斗行动上限"
        )
        self._maximum = positive_int(
            participants.get("玩家上限"), "宗门战.参战.玩家上限"
        )
        self._history_page_size = self._data.page_limit()
        self._behavior = strict_text(
            require_mapping(rule.get("状态"), "宗门战.状态").get("行为"),
            "宗门战.状态.行为",
        )
        if self._state.state_type(self._behavior) != "行为":
            raise JsonDataError("宗门战状态必须引用行为状态")
        self._initialized = True
        return self.status()

    def status(self) -> SectWarStatus:
        return SectWarStatus(self._initialized, self._seconds, self._maximum)

    @_replayable("发起宗门战")
    async def challenge(
        self, game_user_id: str, target_name: str, request_id: str
    ) -> SectWarView:
        member, guards = await self._actor_guards(game_user_id)
        target = await self._db.get_shared_entity_by_name("宗门", target_name.strip())
        if target is None or target.entity_id == member.sect_id:
            raise TargetInvalid()
        # 复用同一战书列表处理过期记录与进行中的战争。
        sect_guards = await self._sect_guards((member.sect_id, target.entity_id))
        records = await self._records()
        if await self._expire_for_sects(
            (member.sect_id, target.entity_id), game_user_id, records
        ):
            records = await self._records()
        if self._has_active(records, member.sect_id) or self._has_active(
            records, target.entity_id
        ):
            raise ActiveExists()
        war_id = uuid4().hex[:20]
        now = _now()
        value = {
            "名称": f"宗门战-{war_id }",
            "宗门战编号": war_id,
            "状态": "待应战",
            "甲方": member.sect_id,
            "乙方": target.entity_id,
            "甲方名称": str(sect_guards[0].value["名称"]),
            "乙方名称": str(sect_guards[1].value["名称"]),
            "甲方锁定": False,
            "乙方锁定": False,
            "甲方成员": [],
            "乙方成员": [],
            "甲方道侣数": 0,
            "乙方道侣数": 0,
            "创建时间": now.isoformat(),
            "过期时间": (now + timedelta(seconds=self._challenge_seconds)).isoformat(),
            "开始时间": "",
            "结束时间": "",
            "完成时间": "",
            "胜方": "",
            "战报编号": "",
        }
        await self._commit(
            game_user_id,
            request_id,
            "发起宗门战",
            (*guards, *sect_guards, StateMutation(war_id, INVITATION_TYPE, "main", value, 0)),
            {"宗门战编号": war_id, "请求": {"目标名称": target_name.strip()}},
        )
        return await self._view(value)

    @_replayable("接受并开始宗门战")
    async def accept_and_start(self, game_user_id: str, request_id: str) -> SectWarView:
        """接受即开战：预检、快照名单、先写日志、一次事务。"""

        member, actor_guards = await self._actor_guards(game_user_id)
        record = await self._current_record(member.sect_id, game_user_id)
        value = dict(record.value)
        if value.get("状态") != "待应战" or value.get("乙方") != member.sect_id:
            raise CannotAccept()
        sect_guards = await self._sect_guards((str(value["甲方"]), str(value["乙方"])))
        attacker_sect = await self._sect.sect(strict_text(value.get("甲方"), "甲方"))
        defender_sect = await self._sect.sect(strict_text(value.get("乙方"), "乙方"))
        if attacker_sect is None or defender_sect is None:
            raise SectChanged()
        attacker_follow = await self._sect.follow(attacker_sect.sect_id)
        defender_follow = await self._sect.follow(defender_sect.sect_id)
        if (
            attacker_follow is None
            or defender_follow is None
            or attacker_follow.leader_user_id != attacker_sect.leader_user_id
            or defender_follow.leader_user_id != defender_sect.leader_user_id
        ):
            raise FollowRequired()
        if (
            len(attacker_follow.member_user_ids) > self._maximum
            or len(defender_follow.member_user_ids) > self._maximum
        ):
            raise ParticipantLimit()
        left_ids = tuple(attacker_follow.member_user_ids)
        right_ids = tuple(defender_follow.member_user_ids)
        if (
            not left_ids or not right_ids
            or len(set((*left_ids, *right_ids))) != len(left_ids) + len(right_ids)
            or attacker_sect.leader_user_id not in left_ids
            or defender_sect.leader_user_id not in right_ids
        ):
            raise SectChanged()
        follow_guards = []
        state_guards = [row for row in actor_guards if isinstance(row, StateMutation)]
        shared_guards = []
        actor_member = next(row for row in actor_guards if isinstance(row, SharedMemberMutation))
        actor_follow = next(row for row in actor_guards if isinstance(row, SharedEntityMutation))
        if actor_follow.expected_version != defender_follow.version:
            raise SectChanged()
        for group, sect_snapshot in ((attacker_follow, attacker_sect), (defender_follow, defender_sect)):
            follow = await self._db.get_shared_entity("宗门同行", group.sect_id)
            epoch = next(row for row in sect_guards if row.entity_id == group.sect_id)
            if follow is None or follow.version != group.version or epoch.expected_version != sect_snapshot.version:
                raise SectChanged()
            follow_guards.append(SharedEntityMutation("宗门同行", group.sect_id, follow.value, follow.version, check_only=True))
            for user in group.member_user_ids:
                row = await self._db.get_shared_member("宗门", user)
                if (row is None or row.entity_id != group.sect_id
                        or (user == member.game_user_id and row.version != actor_member.expected_version)):
                    raise SectChanged()
                follow_guards.append(SharedMemberMutation("宗门", user, row.entity_id, row.role, row.join_order, row.version, check_only=True))
                if user != member.game_user_id:
                    state_guards.extend(await self._admission(user))
                location = await self._location.current(user)
                shared_guards.append(LocationMutation(user, location.xy, location.version, location.space_type, location.space_id, check_only=True))
        source_guards = await self._source_guards((*left_ids, *right_ids))
        # 同一人物守卫只保留一次，读到不同版本则拒绝本次启动。
        state_guards = self._unique_guards((*state_guards, *source_guards))
        left_companions = 0
        right_companions = 0
        for participant in left_ids:
            if await self._companion.active(participant) is not None:
                left_companions += 1
        for participant in right_ids:
            if await self._companion.active(participant) is not None:
                right_companions += 1
        value["甲方成员"] = list(left_ids)
        value["乙方成员"] = list(right_ids)
        value["甲方道侣数"] = left_companions
        value["乙方道侣数"] = right_companions
        value["甲方锁定"] = True
        value["乙方锁定"] = True
        operations: list[object] = [*shared_guards, *sect_guards, *follow_guards]
        for participants, sect_id in (
            (left_ids, attacker_sect.sect_id),
            (right_ids, defender_sect.sect_id),
        ):
            for participant in participants:
                plan = await self._state.plan_transition(
                    StateTransitionCommand(
                        participant,
                        request_id,
                        "行为",
                        self._behavior,
                        {"宗门战编号": record.entity_id, "宗门编号": sect_id},
                    )
                )
                operations.append(plan.mutation)
        return await self._fight(
            game_user_id,
            request_id,
            record,
            value,
            left_ids,
            right_ids,
            tuple(operations),
            tuple(state_guards),
        )

    @_replayable("拒绝宗门战")
    async def reject(self, game_user_id: str, request_id: str) -> SectWarView:
        member, guards = await self._actor_guards(game_user_id, require_follow=False)
        record = await self._current_record(member.sect_id, game_user_id)
        value = record.value
        if value.get("状态") != "待应战" or value.get("乙方") != member.sect_id:
            raise CannotReject()
        return await self._terminate(
            game_user_id, request_id, record, "已拒绝", "拒绝宗门战", guards
        )

    @_replayable("撤回宗门战")
    async def withdraw(self, game_user_id: str, request_id: str) -> SectWarView:
        member, guards = await self._actor_guards(game_user_id, require_follow=False)
        record = await self._current_record(member.sect_id, game_user_id)
        value = record.value
        if value.get("状态") != "待应战" or value.get("甲方") != member.sect_id:
            raise CannotWithdraw()
        return await self._terminate(
            game_user_id, request_id, record, "已撤回", "撤回宗门战", guards
        )

    async def _fight(
        self,
        game_user_id: str,
        request_id: str,
        record: SharedEntityRecord,
        value: dict[str, object],
        left_ids: tuple[str, ...],
        right_ids: tuple[str, ...],
        base_operations: tuple[object, ...] = (),
        source_guards: tuple[StateMutation, ...] = (),
    ) -> SectWarView:
        left_plan = await self._combatants(left_ids)
        right_plan = await self._combatants(right_ids)
        left = left_plan.combatants
        left_medicines = left_plan.medicines
        left_battle_medicine = left_plan.battle_operations
        left_injuries = left_plan.injuries
        right = right_plan.combatants
        right_medicines = right_plan.medicines
        right_battle_medicine = right_plan.battle_operations
        right_injuries = right_plan.injuries
        medicine_stacks = {**left_medicines, **right_medicines}
        inventory = {
            owner: {stack.stack_key: stack.quantity for stack in stacks}
            for owner, stacks in medicine_stacks.items()
        }
        left = _attach_inventory(
            left, inventory, self._medicine.auto_medicine_threshold
        )
        right = _attach_inventory(
            right, inventory, self._medicine.auto_medicine_threshold
        )
        left_formations, left_formation_operations = await self._formation_specs(
            left_ids
        )
        right_formations, right_formation_operations = await self._formation_specs(
            right_ids
        )
        result = await self._combat.execute(
            CombatRequest(
                left_team=left,
                right_team=right,
                seed=_seed(record.entity_id),
                action_limit=self._actions,
                medicine_definitions=_medicine_definitions(medicine_stacks),
                medicine_selection_strategy=self._medicine.selection_strategy,
                # 只存战报，不存展示包：展示包由战报页面按需重建（`game/cmd/战斗/战报`）。
                # 展示包比战报还大（一次 15 人对 15 人实测几十兆字符），而它每一步都能从
                # 战报现算——存两份等于把同一件事存两遍。
                report=CombatReportSpec(scene="无相境"),
                required_event_kinds=self._injury.settlement_event_kinds(),
                field=CombatFieldSpec(
                    environment_id="610001",
                    scene="无相境",
                    origin="秘境",
                ),
                left_formations=left_formations,
                right_formations=right_formations,
                left_groups=_combat_groups(left_ids, left),
                right_groups=_combat_groups(right_ids, right),
            )
        )
        injury_results = {}
        left_enemy_ids = tuple(item.id for item in result.right_results)
        right_enemy_ids = tuple(item.id for item in result.left_results)
        for item in result.left_results:
            if item.id not in left_injuries:
                # 只结算开战前已准备长期伤势快照的参战者。
                continue
            state, realm_id = left_injuries[item.id]
            injury_results[item.id] = self._injury.evolve(
                state,
                realm_id=realm_id,
                combatant_result=item,
                events=result.events,
                enemy_ids=left_enemy_ids,
                battle_id=record.entity_id,
            )
        for item in result.right_results:
            if item.id not in right_injuries:
                continue
            state, realm_id = right_injuries[item.id]
            injury_results[item.id] = self._injury.evolve(
                state,
                realm_id=realm_id,
                combatant_result=item,
                events=result.events,
                enemy_ids=right_enemy_ids,
                battle_id=record.entity_id,
            )
        consumptions = _consumptions(result.left_results + result.right_results)
        definitions = {
            stack.stack_key: stack
            for stacks in medicine_stacks.values()
            for stack in stacks
        }
        inventory_operations: list[StateMutation] = []
        for owner, used in consumptions.items():
            plan = await self._asset.plan_inventory_changes(
                owner,
                tuple(
                    InventoryAdjustment(
                        definitions[stack_key].medicine_id,
                        definitions[stack_key].grade_id,
                        -quantity,
                    )
                    for stack_key, quantity in sorted(used.items())
                ),
            )
            inventory_operations.extend(plan.operations)
        if _now() >= _time(value["过期时间"]):
            raise CannotAccept()
        now = _now()
        ends_at = now + timedelta(seconds=self._seconds)
        value.update(
            {
                "状态": "战斗中",
                "开始时间": now.isoformat(),
                "结束时间": ends_at.isoformat(),
                "胜方": result.winner_side or "平局",
                "甲方存活": sum(item.alive for item in result.left_results),
                "乙方存活": sum(item.alive for item in result.right_results),
                "战报编号": record.entity_id,
            }
        )
        value["战果"] = {
            item.id: {
                "用户编号": item.owner_id,
                "道侣": item.id.startswith("companion:"),
                "血气": item.health,
                "神魂": item.soul,
                "精神": item.spirit,
                "伤势主体": injury_results[item.id].state.subject_key,
                "伤势": self._injury.serialize(injury_results[item.id].state),
                "伤势版本": injury_results[item.id].state.version,
                "伤势变化": [
                    {
                        "编号": change.injury_id,
                        "名称": change.name,
                        "原层数": change.before_stacks,
                        "现层数": change.after_stacks,
                        "类别": change.category,
                    }
                    for change in injury_results[item.id].changes
                ],
            }
            # 仅将已完成长期伤势结算的参战者写入战果。
            for item in (*result.left_results, *result.right_results)
            if item.id in injury_results
        }
        operations: list[object] = [
            *base_operations,
            StateMutation(record.entity_id, INVITATION_TYPE, "main", None, record.version),
            SharedEntityMutation(ENTITY_TYPE, record.entity_id, value, 0),
        ]
        operations.extend(left_battle_medicine)
        operations.extend(right_battle_medicine)
        operations.extend(inventory_operations)
        operations.extend(left_formation_operations)
        operations.extend(right_formation_operations)
        operations = list(self._state.merge_guard(source_guards, operations))
        # 先写战报：写失败就中止，玩家状态/行为都不动；
        # 状态提交失败的预写战报不会公开，由临时库按保留期清理。
        if self._battle_reports is not None:
            self._battle_reports.save(
                report_id=record.entity_id,
                kind="宗门战",
                participants=(*left_ids, *right_ids),
                finished_at=ends_at.isoformat(),
                finished_timestamp=ends_at.timestamp(),
                report_json=json.dumps(
                    {"战报编号": record.entity_id, "战报": materialize(result.report or {})},
                    ensure_ascii=False,
                ),
            )
        await self._commit(
            game_user_id,
            request_id,
            "接受并开始宗门战",
            tuple(operations),
            {"宗门战编号": record.entity_id, "战报编号": record.entity_id},
        )
        return await self._view(value)

    async def report_is_committed(self, report_id: str) -> bool:
        record = await self._db.get_shared_entity(ENTITY_TYPE, report_id)
        return record is not None and record.value.get("战报编号") == report_id

    async def current(self, game_user_id: str, request_id: str = "") -> SectWarView:
        member = await self._member(game_user_id)
        record = await self._current_record(member.sect_id, game_user_id)
        if record.value.get("状态") == "战斗中" and _now() >= _time(
            record.value.get("结束时间")
        ):
            return await self._settle(
                game_user_id,
                request_id or f"sect-war-settle:{record .entity_id }",
                record,
            )
        return await self._view(record.value)

    async def lifecycle(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> ActivityLifecycle:
        """从宗门战书恢复统一生命周期视图，不触发自动结算。"""

        member = await self._member(game_user_id)
        record = await self._current_record(member.sect_id, game_user_id)
        value = record.value
        status = strict_text(value.get("状态"), "宗门战.状态")
        if status == "战斗中":
            phase = "running"
        elif status == "已结算":
            phase = "settled"
        elif status in _TERMINAL:
            phase = "terminated"
        else:
            phase = "pending"
        participants = _all_participants(value)
        return self._activity.view(
            ActivityFacts(
                activity_type="宗门战",
                activity_id=record.entity_id,
                owner_id=strict_text(value.get("甲方"), "宗门战.甲方"),
                participant_user_ids=participants,
                settlement_user_ids=participants,
                phase=phase,
                started_at=(
                    _time(value.get("开始时间")) if value.get("开始时间") else None
                ),
                ends_at=(
                    _time(value.get("结束时间")) if value.get("结束时间") else None
                ),
                completed_at=(
                    _time(value.get("完成时间")) if value.get("完成时间") else None
                ),
            ),
            game_user_id,
            now=now or _now(),
        )

    async def history(self, game_user_id: str, page: int = 1) -> SectWarHistoryPage:
        member = await self._member(game_user_id)
        normalized_page = _request_positive(page, "页码")
        records = [
            record
            for record in await self._records()
            if member.sect_id in (record.value.get("甲方"), record.value.get("乙方"))
            and record.value.get("状态") in _TERMINAL
        ]
        records.sort(key=lambda item: item.updated_at, reverse=True)
        window = page_window(
            len(records), normalized_page, self._history_page_size, clamp=True
        )
        entries = tuple(
            [
                await self._view(record.value)
                for record in records[window.start : window.stop]
            ]
        )
        return SectWarHistoryPage(
            window.current, window.page_count, window.total, entries
        )

    async def view(self, game_user_id: str, war_id: str) -> SectWarView:
        member = await self._member(game_user_id)
        record = await self._record(war_id)
        if member.sect_id not in (record.value.get("甲方"), record.value.get("乙方")):
            raise NotParticipant()
        return await self._view(record.value)

    async def _settle(
        self, game_user_id: str, request_id: str, record: SharedEntityRecord
    ) -> SectWarView:
        value = dict(record.value)
        if value.get("状态") != "战斗中":
            return await self._view(value)
        if _now() < _time(value.get("结束时间")):
            raise NotEnded()
        result_rows = require_mapping(value.get("战果"), "宗门战.战果")
        result_operations: list[object] = []
        reward_operations: list[object] = []
        for raw in result_rows.values():
            item = require_mapping(raw, "宗门战.战果[]")
            owner = strict_text(item.get("用户编号"), "战果.用户编号")
            if bool(item.get("道侣")):
                result_operations.append(
                    (
                        await self._companion.plan_battle_settlement(
                            owner,
                            health=float(item["血气"]),
                            spirit=float(item["精神"]),
                            soul=float(item["神魂"]),
                        )
                    ).operation
                )
            else:
                result_operations.extend(
                    (
                        await self._character.plan_battle_settlement(
                            owner,
                            health=float(item["血气"]),
                            spirit=float(item["精神"]),
                            soul=float(item["神魂"]),
                        )
                    ).operations
                )
            injuries = self._injury.restore(
                require_mapping(item.get("伤势"), "战果.伤势"),
                game_user_id=owner,
                subject_key=strict_text(item.get("伤势主体"), "战果.伤势主体"),
                version=nonnegative_int(item.get("伤势版本"), "战果.伤势版本"),
            )
            if injuries.entries or injuries.version:
                result_operations.append(self._injury.settlement_mutation(injuries))
        winner = str(value.get("胜方") or "平局")
        value["状态"] = "已结算"
        value["完成时间"] = _now().isoformat()
        release_operations = await self._release_operations(_all_participants(value), record.entity_id)
        plan = SettlementTransactionPlan(
            result_operations=tuple(result_operations),
            reward_operations=tuple(reward_operations),
            release_operations=tuple(release_operations),
            record_operations=(
                SharedEntityMutation(
                    ENTITY_TYPE, record.entity_id, value, record.version
                ),
            ),
        )
        await self._commit(
            game_user_id,
            request_id,
            "结算宗门战",
            plan.command(
                game_user_id=game_user_id,
                request_id=request_id,
                business_type="结算宗门战",
                payload={"宗门战编号": record.entity_id, "胜方": winner},
            ).operations,
            {"宗门战编号": record.entity_id, "胜方": winner},
        )
        return await self._view(value)

    async def _terminate(
        self,
        game_user_id: str,
        request_id: str,
        record: SharedEntityRecord,
        status: str,
        business: str,
        guards: Sequence[DatabaseMutation] = (),
    ) -> SectWarView:
        value = dict(record.value)
        operations: list[object] = list(guards)
        value["状态"] = status
        value["完成时间"] = _now().isoformat()
        operations.insert(
            0,
            self._record_operation(record, value),
        )
        operations.extend(await self._release_operations(_all_participants(value), record.entity_id))
        await self._commit(
            game_user_id,
            request_id,
            business,
            tuple(operations),
            {"宗门战编号": record.entity_id, "状态": status},
        )
        return await self._view(value)

    async def _expire_for_sects(
        self,
        sect_ids: tuple[str, ...],
        game_user_id: str,
        records: Sequence = (),
    ) -> bool:
        """把过期的战书结算掉；`records` 是调用方**刚读过**的全量记录，省掉一次整份读取。

        返回「有没有真的结掉过期战书」——有的话调用方手里那份记录已经旧了，必须重读。
        """

        changed = False
        for record in records or await self._records():
            if not set(sect_ids).intersection(
                (record.value.get("甲方"), record.value.get("乙方"))
            ) or not _expired(record.value):
                continue
            try:
                await self._terminate(
                    game_user_id,
                    f"sect-war-expire:{record .entity_id }",
                    record,
                    "已过期",
                    "宗门战过期",
                )
            except StateConflictError:
                continue
            changed = True
        return changed

    async def _current_record(
        self, sect_id: str, game_user_id: str
    ) -> SharedEntityRecord:
        # 共享战书列表只读取一次，供过期结算与当前记录筛选共用。
        records = await self._records()
        if await self._expire_for_sects((sect_id,), game_user_id, records):
            # 刚结掉一条过期战书：手里那份已经旧了，重读一次（与从前一样准）。
            records = await self._records()
        active = [
            record
            for record in records
            if sect_id in (record.value.get("甲方"), record.value.get("乙方"))
            and record.value.get("状态") not in _TERMINAL
        ]
        if not active:
            raise NoActive()
        active.sort(key=lambda item: item.updated_at, reverse=True)
        return active[0]

    @staticmethod
    def _has_active(records: Sequence, sect_id: str) -> bool:
        """这份战书列表里有没有这个宗门还没了结的一战。"""

        return any(
            sect_id in (record.value.get("甲方"), record.value.get("乙方"))
            and record.value.get("状态") not in _TERMINAL
            for record in records
        )

    async def _formation_specs(
        self, user_ids: Sequence[str]
    ) -> tuple[tuple[CombatFormationSpec, ...], tuple[StateMutation, ...]]:
        """每个人/道侣单位各带自己当前待战阵法；开战读槽并一次性清除。"""

        specs = []
        operations = []
        for game_user_id in user_ids:
            try:
                plan = await self._formation.activation_plan(game_user_id, position=0)
            except FormationError as exc:
                raise FormationMissing() from exc
            if plan is None:
                continue
            specs.append(
                CombatFormationSpec(
                    formation_id=plan.prepared.formation_id,
                    grade=plan.prepared.grade_name,
                    position=plan.profile.position,
                    materials={
                        key: float(value) for key, value in plan.prepared.materials
                    },
                    owner_group=f"玩家编组:{game_user_id }",
                )
            )
            operations.append(plan.operation)
        return tuple(specs), tuple(operations)

    async def _combatants(self, user_ids: tuple[str, ...]) -> SectWarCombatants:
        combatants: list[CombatantSpec] = []
        medicines: dict[str, tuple[RecoveryMedicineStack, ...]] = {}
        battle_operations: list[StateMutation] = []
        injuries = {}
        for game_user_id in user_ids:
            profile = await self._character.profile(game_user_id, include_collections=False)
            treasure, treasure_guard = await self._innate_treasure.plan_active(game_user_id)
            battle_operations.append(treasure_guard)
            recovery_bonus = (
                float(treasure.effect.values["比例"])
                if treasure is not None and treasure.effect.node == "恢复丹生效"
                and treasure.effect.ability == "提高恢复量" else 0.0
            )
            # 把刚读到的人物事实交给它，省掉同一次命令里第二次整份状态读取。
            character = await self._character.combatant(game_user_id, profile=profile)
            character_injuries = await self._injury.state(game_user_id, PLAYER_KEY)
            if profile.prepared_battle_medicine is not None:
                definition = self._medicine.battle(
                    profile.prepared_battle_medicine.medicine_id,
                    profile.prepared_battle_medicine.grade_id,
                )
                character = replace(
                    character,
                    prepared_statuses=(
                        *character.prepared_statuses,
                        self._medicine.prepared_status(definition),
                    ),
                )
                battle_operations.append(
                    (
                        await self._character.plan_battle_medicine(
                            game_user_id, medicine=None
                        )
                    ).operation
                )
            character = replace(
                character,
                combat_group_id=f"玩家编组:{game_user_id }",
                group_role="主战者",
                prepared_statuses=character.prepared_statuses,
                prepared_injuries=self._injury.prepared_injuries(character_injuries),
                medicine_multiplier=1 + recovery_bonus,
            )
            injuries[character.id] = (character_injuries, profile.realm_id)
            combatants.append(character)
            companion = await self._companion.combatant(game_user_id)
            if companion is not None:
                instance = await self._companion.active_instance(game_user_id)
                companion_injuries = await self._injury.state(
                    game_user_id, companion_subject(instance.instance.companion_id)
                )
                prepared = instance.instance.prepared_battle_medicine
                if prepared is not None:
                    definition = self._medicine.battle(
                        prepared.medicine_id, prepared.grade_id
                    )
                    companion = replace(
                        companion,
                        prepared_statuses=(
                            *companion.prepared_statuses,
                            self._medicine.prepared_status(definition),
                        ),
                    )
                    battle_operations.extend(
                        (
                            await self._companion.plan_battle_medicine(
                                game_user_id, medicine=None
                            )
                        ).operations
                    )
                companion = replace(
                    companion,
                    combat_group_id=f"玩家编组:{game_user_id }",
                    group_role="主战者",
                    prepared_statuses=companion.prepared_statuses,
                    prepared_injuries=self._injury.prepared_injuries(
                        companion_injuries
                    ),
                )
                injuries[companion.id] = (
                    companion_injuries,
                    instance.instance.realm_id,
                )
                combatants.append(companion)
            medicines[game_user_id] = await self._medicine.recovery_stacks(game_user_id)
        return SectWarCombatants(
            tuple(combatants),
            MappingProxyType(dict(medicines)),
            tuple(battle_operations),
            MappingProxyType(dict(injuries)),
        )

    async def _release_operations(
        self, participants: Sequence[str], war_id: str
    ) -> list[StateMutation]:
        # current_many 批量读取参与者状态，再将快照传给状态转换规划。
        unique = tuple(dict.fromkeys(participants))
        snapshots = {
            value.game_user_id: value
            for value in await self._state.current_many(unique)
        }
        operations = []
        for participant in unique:
            snapshot = snapshots.get(participant)
            if (snapshot is None or snapshot.states["行为"].state_id != self._behavior
                    or snapshot.states["行为"].context.get("宗门战编号") != war_id):
                continue
            plan = await self._state.plan_finish_behavior(
                participant, expected_version=snapshot.version, snapshot=snapshot
            )
            operations.append(plan.mutation)
        return operations

    async def _replay(
        self, user: str, request: str, business: str, spec: Mapping[str, object],
    ) -> SectWarView | None:
        if not isinstance(request, str) or not request.strip():
            raise RequestConflict()
        committed = await self._db.committed_transaction(user, request)
        if committed is None:
            return None
        if committed.receipt.business_type != business or committed.payload.get("请求") != spec:
            raise RequestConflict()
        result = dict(require_mapping(committed.payload["结果"], "宗门战回执"))
        result["ends_at"] = _time(result["ends_at"]) if result["ends_at"] else None
        return SectWarView(**result)

    async def _admission(self, user: str) -> tuple[StateMutation, ...]:
        try:
            return tuple(replace(row, check_only=True) for row in
                         await self._state.plan_guard(user, self._guard_rule))
        except PlayerStateError as exc:
            raise ActorBusy() from exc

    async def _actor_guards(
        self, user: str, *, require_follow: bool = True,
    ) -> tuple[SectMember, tuple[DatabaseMutation, ...]]:
        admission = await self._admission(user)
        member = await self._member(user)
        if not self._sect.is_leader(member.role):
            raise OfficerRequired()
        row = await self._db.get_shared_member("宗门", user)
        if row is None or row.version != member.version:
            raise SectChanged()
        guards = [*admission, SharedMemberMutation("宗门", user, row.entity_id, row.role,
                                                 row.join_order, row.version, check_only=True)]
        if require_follow:
            follow = await self._db.get_shared_entity("宗门同行", member.sect_id)
            if follow is None or follow.value["宗主"] != user:
                raise FollowRequired()
            guards.append(SharedEntityMutation("宗门同行", member.sect_id, follow.value, follow.version, check_only=True))
        return member, tuple(guards)

    async def _sect_guards(self, sect_ids: Sequence[str]) -> tuple[SharedEntityMutation, ...]:
        # 宗门版本同时充当约战仲裁：先读版本，再查战书，提交时同值推进版本。
        guards = []
        for sect_id in sect_ids:
            row = await self._db.get_shared_entity("宗门", sect_id)
            if row is None:
                raise SectChanged()
            guards.append(SharedEntityMutation("宗门", sect_id, row.value, row.version))
        return tuple(guards)

    @staticmethod
    def _unique_guards(rows: Sequence[StateMutation]) -> tuple[StateMutation, ...]:
        result = {}
        for row in rows:
            key = (row.game_user_id, row.state_type, row.state_key)
            if key in result and result[key] != row:
                raise SectChanged()
            result[key] = row
        return tuple(result.values())

    async def _source_guards(self, users: Sequence[str]) -> tuple[StateMutation, ...]:
        # 仅锁参战构筑、伤势、待战槽和恢复丹；缺失槽同样核验，避免预检后新装入。
        rows = []
        recovery_ids = tuple(key for key in self._data.entities("丹药") if self._medicine.is_recovery(key))
        for user in users:
            addresses = [StateAddress(user, kind, "main") for kind in
                         ("character", "player_state", "cultivation", "weapon_slot", "bloodline_dna", "companion_active", "prepared_formation")]
            slot_address = StateAddress(user, "weapon_slot", "main")
            weapon_slot = await self._db.get(slot_address)
            if weapon_slot is not None:
                addresses.append(StateAddress(user, "weapon_instance", str(weapon_slot.value["装备"])))
            active = await self._db.get(StateAddress(user, "companion_active", "main"))
            subjects = [PLAYER_KEY]
            if active is not None:
                companion_id = strict_text(active.value["道侣编号"], "道侣编号")
                # 首次参战由道侣核心确定世界 DNA，再锁定正式构筑来源。
                await self._companion.combatant(user)
                addresses.extend((StateAddress(user, "companion_relation", companion_id),
                                  StateAddress(user, "companion_instance", companion_id),
                                  StateAddress(companion_id, "companion_dna", "main")))
                subjects.append(companion_subject(companion_id))
            addresses.extend(StateAddress(user, "injury", subject) for subject in subjects)
            addresses.extend(StateAddress(user, "inventory", grade + key)
                             for key in recovery_ids for grade in self._asset.inventory_grade_ids(key))
            records = {row.address: row for row in await self._db.get_many(tuple(addresses))}
            if (records.get(StateAddress(user, "companion_active", "main")) != active
                    or records.get(slot_address) != weapon_slot):
                raise SectChanged()
            for address in addresses:
                row = records.get(address)
                rows.append(StateMutation(address.game_user_id, address.state_type, address.state_key,
                                          row.value if row else None, row.version if row else 0, check_only=True))
        return self._unique_guards(rows)

    async def _member(self, game_user_id: str) -> SectMember:
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise NotMember()
        return member

    async def _records(self) -> tuple[SharedEntityRecord, ...]:
        letters = await self._db.scan_state_types((INVITATION_TYPE,))
        records = {
            row.address.game_user_id: SharedEntityRecord(
                INVITATION_TYPE, row.address.game_user_id, row.value, row.version, row.updated_at,
            ) for row in letters
        }
        # 正式战斗事实优先；即使短期库留下孤立战书，也不能重复开战。
        records.update({row.entity_id: row for row in await self._db.list_shared_entities(ENTITY_TYPE)})
        return tuple(records.values())

    @staticmethod
    def _record_operation(record: SharedEntityRecord, value):
        if record.entity_type == INVITATION_TYPE:
            return StateMutation(record.entity_id, INVITATION_TYPE, "main", value, record.version)
        return SharedEntityMutation(ENTITY_TYPE, record.entity_id, value, record.version)

    async def _record(self, war_id: str) -> SharedEntityRecord:
        identifier = str(war_id or "").strip()
        record = await self._db.get_shared_entity(ENTITY_TYPE, identifier)
        if record is not None:
            return record
        letter = await self._db.get(StateAddress(identifier, INVITATION_TYPE, "main"))
        if letter is None:
            raise BookNotFound()
        return SharedEntityRecord(INVITATION_TYPE, identifier, letter.value, letter.version, letter.updated_at)

    async def _view(self, raw: Mapping[str, object]) -> SectWarView:
        return SectWarView(
            war_id=str(raw.get("宗门战编号")),
            attacker_sect_id=str(raw.get("甲方")),
            defender_sect_id=str(raw.get("乙方")),
            attacker_name=strict_text(raw["甲方名称"], "甲方名称"),
            defender_name=strict_text(raw["乙方名称"], "乙方名称"),
            status=str(raw.get("状态")),
            attacker_count=len(raw["甲方成员"]),
            defender_count=len(raw["乙方成员"]),
            ends_at=_time(raw.get("结束时间")) if raw.get("结束时间") else None,
            winner=str(raw.get("胜方") or ""),
            attacker_locked=bool(raw.get("甲方锁定")),
            defender_locked=bool(raw.get("乙方锁定")),
            report_id=str(raw.get("战报编号") or ""),
            attacker_companion_count=nonnegative_int(
                raw["甲方道侣数"], "宗门战.甲方道侣数"
            ),
            defender_companion_count=nonnegative_int(
                raw["乙方道侣数"], "宗门战.乙方道侣数"
            ),
        )

    async def _commit(
        self,
        game_user_id: str,
        request_id: str,
        business: str,
        operations: Sequence[DatabaseMutation],
        payload: Mapping[str, object],
    ) -> None:
        if business in {"发起宗门战", "接受并开始宗门战", "拒绝宗门战", "撤回宗门战"}:
            war = next(row for row in operations
                       if (isinstance(row, SharedEntityMutation) and row.entity_type == ENTITY_TYPE)
                       or (isinstance(row, StateMutation) and row.state_type == INVITATION_TYPE and row.value is not None))
            if business == "接受并开始宗门战" and _now() >= _time(war.value["过期时间"]):
                raise CannotAccept()
            view = asdict(await self._view(war.value))
            view["ends_at"] = view["ends_at"].isoformat() if view["ends_at"] else None
            payload = {**payload, "请求": payload.get("请求", {}), "结果": view}
        await self._db.commit(
            TransactionCommand(
                game_user_id, request_id, business, tuple(operations), payload
            )
        )


def _attach_inventory(
    combatants: Sequence[CombatantSpec],
    inventory: Mapping[str, Mapping[str, int]],
    threshold: float,
) -> tuple[CombatantSpec, ...]:
    seen: set[str] = set()
    result = []
    for combatant in combatants:
        owner = combatant.inventory_owner_id
        current = inventory.get(owner, {}) if owner not in seen else {}
        seen.add(owner)
        result.append(
            replace(
                combatant,
                inventory=current,
                medicine_threshold=threshold,
                statuses=(),
                cooldowns={},
                shield=0,
                skill_cursor=0,
            )
        )
    return tuple(result)


def _medicine_definitions(
    values: Mapping[str, Sequence[RecoveryMedicineStack]],
) -> tuple[CombatMedicineSpec, ...]:
    definitions = {}
    for stacks in values.values():
        for stack in stacks:
            definitions[stack.stack_key] = CombatMedicineSpec(
                stack.stack_key,
                stack.medicine_id,
                stack.grade_id,
                stack.recovery_percentages,
                stack.grade_order,
            )
    return tuple(definitions.values())


def _consumptions(results: Sequence[CombatantResult]) -> dict[str, Counter[str]]:
    values: dict[str, Counter[str]] = {}
    for result in results:
        if result.inventory_owner_id:
            values.setdefault(result.inventory_owner_id, Counter()).update(
                result.consumed_items
            )
    return values


def _all_participants(value: Mapping[str, object]) -> tuple[str, ...]:
    return _stored_texts(value["甲方成员"], "甲方成员") + _stored_texts(
        value["乙方成员"], "乙方成员"
    )


def _combat_groups(
    user_ids: tuple[str, ...], combatants: Sequence[CombatantSpec]
) -> tuple[CombatGroupSpec, ...]:
    by_owner: dict[str, list[str]] = {
        str(game_user_id): [] for game_user_id in user_ids
    }
    for value in combatants:
        if value.owner_id in by_owner:
            by_owner[value.owner_id].append(value.id)
    return tuple(
        CombatGroupSpec(
            combat_group_id=f"玩家编组:{game_user_id }",
            member_ids=tuple(member_ids),
            primary_ids=tuple(member_ids),
        )
        for game_user_id, member_ids in by_owner.items()
        if member_ids
    )


def _side(value: Mapping[str, object], sect_id: str) -> str:
    if value.get("甲方") == sect_id:
        return "甲方"
    if value.get("乙方") == sect_id:
        return "乙方"
    return ""


def _expired(value: Mapping[str, object]) -> bool:
    return (
        value.get("状态") == "待应战"
        and bool(value.get("过期时间"))
        and _now() >= _time(value.get("过期时间"))
    )


def _request_positive(value: int, label: str) -> int:
    return positive_int(value, label, error=SectWarError)


def _stored_texts(value: int, label: str) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是数组")
    return tuple(strict_text(item, f"{label }[]") for item in value)


def _stored_xy(value: int) -> tuple[int, int]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or len(value) != 2
    ):
        raise JsonDataError("宗门战坐标必须是xy")
    x, y = value
    if (
        isinstance(x, bool)
        or isinstance(y, bool)
        or not isinstance(x, int)
        or not isinstance(y, int)
    ):
        raise JsonDataError("宗门战坐标必须是整数xy")
    return x, y


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _time(value: int) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise JsonDataError("宗门战时间不是合法ISO时间") from exc
    if parsed.tzinfo is None:
        raise JsonDataError("宗门战时间必须包含时区")
    return parsed.astimezone(timezone.utc)


def _seed(value: int) -> int:
    return int.from_bytes(hashlib.sha256(value.encode()).digest()[:8], "big")


__all__ = ["ENTITY_TYPE", "STATE_TYPE", "SectWarService"]
