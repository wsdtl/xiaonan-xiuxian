"""预计算、按时解封并原子结算普通探险。"""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from plugins.xiuxian.game.core.database import replay_after_race
from launch.log import logger
from plugins.xiuxian.game.core.activity import (
    ActivityFacts,
    ActivityLifecycle,
    ActivityLifecycleService,
)
from plugins.xiuxian.game.core.activity_shared import (
    ActivityRetention,
    parse_time,
    participants,
    utc,
)
from plugins.xiuxian.game.core.asset import (
    AssetService,
    CultivationAcquisition,
    InventoryAdjustment,
    ItemRef,
    format_item_ref,
    parse_item_ref,
)
from plugins.xiuxian.game.core.battle_rewards import (
    LootRules, PlayerLoot, allocate_battle_loot, eligible_loot_players,
)
from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.combat import (
    CombatantSpec,
    CombatFieldSpec,
    CombatFormationSpec,
    CombatGroupSpec,
    CombatMedicineSpec,
    CombatReportSpec,
    CombatRequest,
    CombatService,
)
from plugins.xiuxian.game.core.companion import CompanionService
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    boolean,
    require_mapping,
    materialize,
    nonnegative_int,
    number,
    positive_int,
    sequence,
    strict_text,
    nonempty_text,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    DatabaseMutation,
    LocationMutation,
    SettlementTransactionPlan,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
    TransactionReceipt,
)
from plugins.xiuxian.game.core.database import BattleReportSink
from plugins.xiuxian.game.core.enemy import EnemyInstance, EnemyService
from plugins.xiuxian.game.core.formation import FormationService
from plugins.xiuxian.game.core.injury import (
    PLAYER_KEY, InjuryService, InjuryStack, InjuryStackChange, companion_subject,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureService,
)
from plugins.xiuxian.game.core.location import LocationService, PlayerLocation
from plugins.xiuxian.game.core.medicine import MedicineService, RecoveryMedicineStack
from plugins.xiuxian.game.core.player_state import (
    PlayerStateConflictError,
    PlayerStateService,
    StateSlot,
    StateTransitionCommand,
)
from plugins.xiuxian.game.core.world import LocationQuery, LocationView, WorldService

from .contracts import (
    ExplorationSession,
    ExplorationSettlementPlan,
    ExplorationCharacterSummary,
    ExplorationConflictError,
    ExplorationLeaderRequiredError,
    ExplorationNoActiveError,
    ExplorationProgress,
    ExplorationSettlement,
    ExplorationTreasure,
    ExplorationStartCommand,
    ExplorationStarted,
    ExplorationStateError,
    ExplorationStatus,
    ExplorationUserSummary,
)

SESSION_STATE = "exploration_session"
BATTLE_STATE = "exploration_battle"
LATEST_STATE = "exploration_latest"
SETTLEMENT_STATE = "exploration_settlement"
LATEST_KEY = "main"

ACTIVITY_RETENTION = ActivityRetention(
    (SESSION_STATE, SETTLEMENT_STATE, BATTLE_STATE), ((LATEST_STATE, LATEST_KEY),), "探险编号",
    child_record_types=(BATTLE_STATE,),
)


class ExplorationService:
    """拥有普通探险会话及逐场结果的唯一核心边界。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        world: WorldService,
        location: LocationService,
        character: CharacterService,
        companion: CompanionService,
        asset: AssetService,
        player_state: PlayerStateService,
        enemy: EnemyService,
        formation: FormationService,
        combat: CombatService,
        activity: ActivityLifecycleService,
        innate_treasure: InnateTreasureService,
        medicine: MedicineService | None = None,
        injury: InjuryService | None = None,
        battle_reports: BattleReportSink | None = None,
    ) -> None:
        self._data = data
        self._database = database
        self._world = world
        self._location = location
        self._character = character
        self._companion = companion
        self._asset = asset
        self._player_state = player_state
        self._enemy = enemy
        self._formation = formation
        self._combat = combat
        self._activity = activity
        self._innate_treasure = innate_treasure
        self._medicine = medicine
        self._injury = injury
        self._battle_reports = battle_reports
        self._initialized = False
        self._rules: Mapping[str, object] = {}
        self._maximum_participants = 0
        self._state_id = ""
        self._default_tier = ""
        self._optional_tiers: tuple[str, ...] = ()

    def initialize(self) -> ExplorationStatus:
        if self._initialized:
            raise RuntimeError("探险核心已经初始化")
        if self._medicine is None or not self._medicine.status().initialized:
            raise RuntimeError("丹药核心必须先于探险核心启动")
        if self._injury is None or not self._injury.status().initialized:
            raise RuntimeError("长期伤势核心必须先于探险核心启动")
        if not self._activity.status().initialized:
            raise RuntimeError("异步玩法生命周期核心必须先于探险核心启动")
        if not self._innate_treasure.status().initialized:
            raise RuntimeError("先天灵宝核心必须先于探险核心启动")
        rules = self._data.dataset("玩法规则").get("探险")
        self._rules = _require_mapping(rules, "玩法/探险/规则/探险.json")
        seconds = _require_positive_int(self._rules.get("每场秒数"), "探险.每场秒数")
        maximum = _require_positive_int(self._rules.get("最多场数"), "探险.最多场数")
        duration = _require_positive_int(self._rules.get("持续秒数"), "探险.持续秒数")
        if seconds * maximum != duration:
            raise JsonDataError("探险持续秒数必须等于每场秒数乘最多场数")
        self._maximum_participants = _require_positive_int(
            self._rules.get("参与用户上限"), "探险.参与用户上限"
        )
        self._state_id = _require_text(self._rules.get("行为状态"), "探险.行为状态")
        if self._player_state.state_type(self._state_id) != "行为":
            raise JsonDataError("探险.行为状态必须引用行为状态")
        _require_positive_int(self._rules.get("战斗行动上限"), "探险.战斗行动上限")
        self._default_tier = _require_text(self._rules.get("默认阶级"), "探险.默认阶级")
        self._optional_tiers = _require_texts(self._rules.get("可选阶级"), "探险.可选阶级")
        if self._default_tier not in self._optional_tiers:
            raise JsonDataError("探险.默认阶级必须属于可选阶级")
        # 同行道侣按「并肩」进正式参战名单，且允许没有道侣（「可无」）。声明写在数据里，
        # 判定在编组处；这里把它读死，免得数据说一套、实现做另一套。
        # 注意数据装载后已被冻结（数组是元组、对象是只读映射），要按结构比而不是按字面比。
        companion_rule = self._rules.get("同行道侣")
        if not (
            isinstance(companion_rule, Sequence)
            and len(companion_rule) == 1
            and isinstance(companion_rule[0], Mapping)
            and dict(companion_rule[0]) == {"方式": "并肩", "要求": "可无"}
        ):
            raise JsonDataError("探险同行道侣必须是并肩且可无")
        settlement = require_mapping(self._rules.get("战斗结算"), "探险.战斗结算")
        if (set(settlement) != {"战利品触发", "战利品资格", "全灭战利品保底", "武器经验"}
                or settlement.get("战利品触发") != "击败敌人"
                or settlement.get("战利品资格") != "本人或参战道侣存活"
                or settlement.get("武器经验") != "存活参战角色等额发放"):
            raise JsonDataError("探险战斗结算须声明击败敌人、角色存活资格及武器经验等额发放")
        self._all_dead_loot = boolean(settlement.get("全灭战利品保底"), "探险.全灭战利品保底")
        card_categories = self._data.build_card_sections()
        self._loot_rules = LootRules.load(
            require_mapping(self._data.dataset("战斗规则").get("战利品分配"), "战利品分配"),
            card_categories,
        )
        self._reward_card_categories = {
            item_id: category for category in card_categories for item_id in self._data.entities(category)
        }
        self._initialized = True
        return self.status()

    @property
    def behavior_state_id(self) -> str:
        """当前玩法规则装载的行为状态编号。"""
        return self._state_id

    def status(self) -> ExplorationStatus:
        return ExplorationStatus(
            self._initialized,
            int(self._rules.get("每场秒数", 0)),
            int(self._rules.get("最多场数", 0)),
            int(self._rules.get("战斗行动上限", 0)),
        )

    @replay_after_race("command")
    async def start(
        self, command: ExplorationStartCommand, *, guard_operations: tuple[DatabaseMutation, ...] = (),
    ) -> ExplorationStarted:
        self._require_initialized()
        owner = _user_id(command.owner_user_id)
        participants = _participants(
            owner, command.participant_user_ids, self._maximum_participants
        )
        replay = await self._start_replay(
            owner, command.request_id, participants, command.seed, command.started_at,
            single_battle=command.single_battle,
        )
        if replay is not None:
            return replay
        seed = (
            command.seed
            if command.seed is not None
            else _stable_seed(owner, command.request_id)
        )
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise TypeError("探险种子必须是整数")
        started_at = utc(command.started_at, label="时间", naive="reject")
        session_id = hashlib.sha256(
            f"{owner }\0{command .request_id }".encode()
        ).hexdigest()[:24]
        if command.tier and str(command.tier).strip():
            selected_tier = _require_text(command.tier, "探险.阶级")
            if selected_tier not in self._optional_tiers:
                raise ExplorationStateError(f"未知阶级:{selected_tier}")
        else:
            selected_tier = self._default_tier

        locations, location = await self._start_location(participants)

        formation_plans = []
        formation_specs = []
        for game_user_id in participants:
            plan = await self._formation.activation_plan(game_user_id, position=0)
            if plan is None:
                continue
            formation_plans.append(plan)
            formation_specs.append(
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

        transition_plans = []
        admission_guards: list[StateMutation] = []
        combatants: list[CombatantSpec] = []
        medicines: dict[str, tuple[RecoveryMedicineStack, ...]] = {}
        character_names: dict[str, str] = {}
        battle_medicine_operations: list[StateMutation] = []
        injury_states = {}
        combatant_realms: dict[str, str] = {}
        player_group_members: dict[str, list[str]] = {}
        companion_count = 0
        treasure_snapshots: dict[str, dict[str, object] | None] = {}
        medicine_ratios: dict[str, float] = {}
        public_profiles = {
            value.game_user_id: value
            for value in await self._character.public_profiles(participants)
        }
        for game_user_id in participants:
            try:
                admission_guards.extend(await self._player_state.plan_guard(
                    game_user_id, "空闲或托管且可行动",
                ))
            except PlayerStateConflictError as exc:
                name = public_profiles.get(game_user_id)
                raise ExplorationConflictError(
                    f"{name.name if name else '有参与用户'}无法开始探险:{exc}"
                ) from exc
            transition_plans.append(
                await self._player_state.plan_transition(
                    StateTransitionCommand(
                        game_user_id=game_user_id,
                        request_id=command.request_id,
                        state_type="行为",
                        target_state_id=self._state_id,
                        context={
                            "探险编号": session_id,
                            "发起者": owner,
                            "参与人数": len(participants),
                        },
                    )
                )
            )
            profile = await self._character.profile(game_user_id, include_collections=False)
            active_treasure, treasure_guard = await self._innate_treasure.plan_active(game_user_id)
            battle_medicine_operations.append(treasure_guard)
            treasure_snapshots[game_user_id] = (
                {
                    "编号": active_treasure.treasure_id,
                    "名称": active_treasure.name,
                    "权柄": active_treasure.authority,
                    "节点": active_treasure.effect.node,
                    "能力": active_treasure.effect.ability,
                    "数值": dict(active_treasure.effect.values),
                }
                if active_treasure is not None
                else None
            )
            medicine_ratios[game_user_id] = (
                float(active_treasure.effect.values["比例"])
                if active_treasure is not None
                and active_treasure.effect.node == "恢复丹生效"
                and active_treasure.effect.ability == "提高恢复量"
                else 0.0
            )
            player = await self._character.combatant(game_user_id)
            player_injuries = await self._injury.state(game_user_id, PLAYER_KEY)
            if profile.prepared_battle_medicine is not None:
                definition = self._medicine.battle(
                    profile.prepared_battle_medicine.medicine_id,
                    profile.prepared_battle_medicine.grade_id,
                )
                player = replace(
                    player,
                    prepared_statuses=(
                        *player.prepared_statuses,
                        self._medicine.prepared_status(definition),
                    ),
                )
                battle_medicine_operations.append(
                    (
                        await self._character.plan_battle_medicine(
                            game_user_id, medicine=None
                        )
                    ).operation
                )
            player = replace(
                player,
                combat_group_id=f"玩家编组:{game_user_id }",
                group_role="主战者",
                prepared_statuses=player.prepared_statuses,
                prepared_injuries=self._injury.prepared_injuries(player_injuries),
                medicine_multiplier=1 + medicine_ratios[game_user_id],
            )
            injury_states[player.id] = player_injuries
            combatant_realms[player.id] = profile.realm_id
            character_names[game_user_id] = player.name
            combatants.append(player)
            player_group_members[game_user_id] = [player.id]
            companion = await self._companion.combatant(game_user_id)
            if companion is not None:
                current_companion = await self._companion.active_instance(game_user_id)
                companion_injuries = await self._injury.state(
                    game_user_id,
                    companion_subject(current_companion.instance.companion_id),
                )
                prepared = current_companion.instance.prepared_battle_medicine
                if prepared is not None:
                    definition = self._medicine.battle(
                        prepared.medicine_id,
                        prepared.grade_id,
                    )
                    companion = replace(
                        companion,
                        prepared_statuses=(
                            *companion.prepared_statuses,
                            self._medicine.prepared_status(definition),
                        ),
                    )
                    battle_medicine_operations.extend(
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
                injury_states[companion.id] = companion_injuries
                combatant_realms[companion.id] = current_companion.instance.realm_id
                combatants.append(companion)
                player_group_members[game_user_id].append(companion.id)
                companion_count += 1
            medicines[game_user_id] = await self._medicine.recovery_stacks(game_user_id)

        initial_unit_count = len(combatants)
        ally_groups = tuple(
            CombatGroupSpec(
                combat_group_id=f"玩家编组:{game_user_id }",
                member_ids=tuple(player_group_members[game_user_id]),
                primary_ids=tuple(player_group_members[game_user_id]),
            )
            for game_user_id in participants
        )
        source = random.Random(seed)
        reward_source = random.Random(seed)
        virtual_inventory = {
            game_user_id: {
                _owner_stack_key(game_user_id, stack.stack_key): stack.quantity
                for stack in stacks
            }
            for game_user_id, stacks in medicines.items()
        }
        medicine_definitions = _medicine_definitions(medicines)
        user_results = {
            game_user_id: {
                "人物": character_names[game_user_id],
                "角色": {},
                "消耗": Counter(),
                "掉落": Counter(),
                "武器": [],
                "灵石": 0,
                "灵宝快照": treasure_snapshots[game_user_id],
                "先天灵宝": None,
            }
            for game_user_id in participants
        }
        for combatant in combatants:
            user_results[combatant.owner_id]["角色"][combatant.id] = {
                "名称": combatant.name,
                "道侣": combatant.id.startswith("companion:"),
                "主体": injury_states[combatant.id].subject_key,
                "伤势": self._injury.serialize(injury_states[combatant.id]),
                "伤势版本": injury_states[combatant.id].version,
                "伤势变化": [],
                "剩余伤势": [
                    dict(value)
                    for value in self._injury.summary(
                        injury_states[combatant.id]
                    ).entries
                ],
                "初始血气": _initial_resource(combatant, "血气"),
                "初始精神": _initial_resource(combatant, "精神"),
                "初始神魂": _initial_resource(combatant, "神魂"),
                "血气": _initial_resource(combatant, "血气"),
                "精神": _initial_resource(combatant, "精神"),
                "神魂": _initial_resource(combatant, "神魂"),
                "血气上限": float(combatant.attributes.get("血气上限", 0)),
                "精神上限": float(combatant.attributes.get("精神上限", 0)),
                "神魂上限": float(combatant.attributes.get("神魂上限", 0)),
                "存活": _initial_resource(combatant, "血气") > 0
                and _initial_resource(combatant, "神魂") > 0,
                "武器经验": 0,
            }
        current = {value.id: value for value in combatants}
        battle_values: list[dict[str, object]] = []
        battle_report_ids: list[str] = []
        defeated_total = 0
        status = self.status()
        battle_limit = 1 if command.single_battle else status.maximum_battles
        for battle_index in range(1, battle_limit + 1):
            party = list(current.values())
            living = [
                value
                for value in party
                if (value.health or 0) > 0 and (value.soul or 0) > 0
            ]
            if not living:
                break
            party = living
            cultivator = bool(location.cultivator_tiers)
            beast = bool(location.beast_tiers)
            if not cultivator and not beast:
                raise ExplorationStateError("地点没有修士或灵兽阶级区间")
            if cultivator and beast:
                use_cultivator = source.random() < 0.5
            else:
                use_cultivator = cultivator
            if use_cultivator:
                count_range = location.cultivator_count
                kind = "修士"
            else:
                count_range = location.beast_count
                kind = "灵兽"
            if len(count_range) != 2:
                raise ExplorationStateError(f"地点缺少{kind }数量区间")
            tier = selected_tier
            enemy_groups = self._enemy.generate_groups(
                pool_names=(f"{tier }{kind }",),
                group_count=1,
                unit_count_range=count_range,
                seed=source.getrandbits(64),
                instance_prefix=f"{session_id }:{battle_index }",
                required_tier=tier,
            )
            enemies = tuple(item for group in enemy_groups for item in group.combatants)
            enemy_group_specs = tuple(
                CombatGroupSpec(
                    combat_group_id=group.combat_group_id,
                    member_ids=tuple(item.combatant.id for item in group.combatants),
                    primary_ids=group.primary_ids,
                )
                for group in enemy_groups
            )
            left = _attach_inventory(
                party,
                virtual_inventory,
                self._medicine.auto_medicine_threshold,
            )
            result = await self._combat.execute(
                CombatRequest(
                    left_team=tuple(left),
                    right_team=tuple(value.combatant for value in enemies),
                    seed=source.getrandbits(64),
                    action_limit=status.action_limit,
                    report=CombatReportSpec(scene="探险"),
                    required_event_kinds=self._injury.settlement_event_kinds(),
                    medicine_definitions=_carried_medicine_definitions(
                        medicine_definitions, left
                    ),
                    medicine_selection_strategy=self._medicine.selection_strategy,
                    field=CombatFieldSpec(
                        environment_id=location.environment_id,
                        scene=location.location_name or location.terrain,
                        origin="地表",
                        xy=location.xy,
                        altitude=location.altitude,
                        terrain=location.terrain,
                    ),
                    left_formations=tuple(formation_specs) if battle_index == 1 else (),
                    left_groups=_party_groups(
                        ally_groups, {value.id for value in party}
                    ),
                    right_groups=enemy_group_specs,
                )
            )
            enemy_by_id = {value.combatant.id: value for value in enemies}
            defeated = [
                enemy_by_id[value.id]
                for value in result.right_results
                if value.id in enemy_by_id and not value.alive
            ]
            party_by_id = {value.id: value for value in party}
            formal_left_by_id = {
                value.id: value
                for value in result.left_results
                if value.id in party_by_id
            }
            if formal_left_by_id.keys() != party_by_id.keys():
                raise ExplorationStateError("战斗结果缺少我方正式参战者")
            formal_left_results = tuple(
                formal_left_by_id[combatant_id] for combatant_id in party_by_id
            )
            defeated_total += len(defeated)
            living_users = {
                value.owner_id
                for value in formal_left_results
                if value.alive and value.owner_id
            }
            receivers = eligible_loot_players(
                living_users, participants, defeated=bool(defeated), all_dead_fallback=self._all_dead_loot,
            )
            allocations = allocate_battle_loot(
                tuple(enemy.reward for enemy in defeated), receivers, self._loot_rules,
                seed=reward_source.getrandbits(64),
            )
            # 本场每人的明细：提前结束要按「已跑完的场次」发奖，而聚合结果只有终局值、拆不出来，
            # 所以逐场把每人这一场的所得与**该场结束时的状态快照**记下来。
            detail: dict[str, dict[str, object]] = {
                game_user_id: {
                    "灵石": 0,
                    "掉落": {},
                    "武器": [],
                    "消耗": Counter(),
                    "状态快照": {},
                }
                for game_user_id in participants
            }
            for game_user_id, allocation in allocations.items():
                user_results[game_user_id]["灵石"] += allocation.spirit_stones
                user_results[game_user_id]["掉落"].update(allocation.items)
                user_results[game_user_id]["武器"].extend(allocation.weapons)
                detail[game_user_id]["灵石"] = allocation.spirit_stones
                detail[game_user_id]["武器"] = allocation.weapons
                detail[game_user_id]["掉落"] = {
                    format_item_ref(ItemRef(item=item_id, grade=grade_id)): quantity
                    for (item_id, grade_id), quantity in allocation.items.items()
                }
            # 双份设定：本注释 + 文档/设计/基础玩法规则.md。
            # 探险只增加每名正式参战角色自己的武器经验，不增加人物或道侣经验。
            weapon_experience = sum(
                value.reward.weapon_experience for value in defeated
            )
            for value in formal_left_results:
                if not value.alive:
                    continue
                before = party_by_id[value.id]
                user_results[before.owner_id]["角色"].setdefault(
                    before.id,
                    {
                        "名称": before.name,
                        "道侣": before.id.startswith("companion:"),
                        "武器经验": 0,
                    },
                )["武器经验"] += weapon_experience
            current = {}
            for value in formal_left_results:
                before = party_by_id[value.id]
                evolution = self._injury.evolve(
                    injury_states[value.id],
                    realm_id=combatant_realms[value.id],
                    combatant_result=value,
                    events=result.events,
                    enemy_ids=tuple(enemy_by_id),
                    battle_id=f"{session_id }:{battle_index :02d}",
                )
                injury_states[value.id] = evolution.state
                current[value.id] = replace(
                    before,
                    health=value.health,
                    spirit=value.spirit,
                    soul=value.soul,
                    shield=0,
                    statuses=(),
                    prepared_statuses=(),
                    prepared_injuries=self._injury.prepared_injuries(evolution.state),
                    cooldowns={},
                    inventory={},
                    skill_cursor=0,
                )
                record = user_results[value.owner_id]["角色"].setdefault(
                    value.id,
                    {
                        "名称": value.name,
                        "道侣": value.id.startswith("companion:"),
                        "主体": evolution.state.subject_key,
                        "武器经验": 0,
                    },
                )
                record["血气"] = value.health
                record["精神"] = value.spirit
                record["神魂"] = value.soul
                record["存活"] = value.alive
                record["伤势"] = self._injury.serialize(evolution.state)
                record["伤势版本"] = evolution.state.version
                record.setdefault("伤势变化", []).extend(
                    [
                        {
                            "编号": change.injury_id,
                            "名称": change.name,
                            "原层数": change.before_stacks,
                            "现层数": change.after_stacks,
                            "类别": change.category,
                        }
                        for change in evolution.changes
                    ]
                )
                record["剩余伤势"] = [
                    dict(item) for item in self._injury.summary(evolution.state).entries
                ]
                user_results[value.owner_id]["消耗"].update(value.consumed_items)
                detail[value.owner_id]["消耗"].update(value.consumed_items)
                if not record["道侣"] and value.consumed_items:
                    record["人物已服恢复丹"] = True
            for game_user_id in participants:
                owner_results = [
                    value
                    for value in formal_left_results
                    if value.owner_id == game_user_id
                ]
                if owner_results:
                    virtual_inventory[game_user_id] = dict(owner_results[0].inventory)
            for game_user_id in participants:
                # 快照要**深拷贝**：后面几场还会往同一份记录里追加伤势变化，浅拷贝会被改掉。
                detail[game_user_id]["状态快照"] = materialize(
                    user_results[game_user_id]["角色"]
                )
            battle_record = _battle_value(
                session_id,
                battle_index,
                defeated,
                allocations,
            )
            battle_record["用户明细"] = materialize(detail)
            battle_values.append(battle_record)
            if result.report:
                if self._battle_reports is None:
                    raise RuntimeError("普通探险核心缺少非资产战报库")
                report_id = f"explore-{session_id }-{battle_index :02d}"
                finished = (
                    datetime.now(timezone.utc) if command.single_battle else
                    started_at + timedelta(seconds=battle_index * status.seconds_per_battle)
                )
                finished_at = finished.isoformat()
                self._battle_reports.save(
                    report_id=report_id,
                    kind="探险",
                    participants=participants,
                    finished_at=finished_at,
                    finished_timestamp=finished.timestamp(),
                    report_json=json.dumps(
                        {
                            "场景": "探险",
                            "场次": battle_index,
                            "阶级": tier,
                            "地点": location.location_name,
                            "参与用户": list(participants),
                            "胜方": result.winner_side or "平局",
                            "行动数": result.actions,
                            "事件数": len(result.events),
                            "战报": materialize(result.report),
                            "完成时间": finished_at,
                        },
                        ensure_ascii=False,
                    ),
                )
                battle_report_ids.append(report_id)

        battle_count = len(battle_values)
        ends_at = started_at + timedelta(
            seconds=battle_count * status.seconds_per_battle
        )
        for game_user_id in participants:
            _apply_treasure_reward(
                user_results[game_user_id],
                self._data,
                self._asset,
            )
        normalized_results = _normalize_user_results(user_results, current)
        consumptions = _consumption_adjustments(medicines, virtual_inventory)
        inventory_plans = {
            game_user_id: await self._asset.plan_inventory_changes(
                game_user_id,
                tuple(
                    InventoryAdjustment(item_id, grade_id, -quantity)
                    for item_id, grade_id, quantity in consumptions[game_user_id]
                ),
            )
            for game_user_id in participants
        }
        session_value = {
            "开始请求": command.request_id,
            "单场探险": command.single_battle,
            "发起者": owner,
            "参与用户": list(participants),
            "地点": location.location_name,
            "坐标": list(location.xy),
            "阶级": selected_tier,
            "初始正式单位数": initial_unit_count,
            "同行道侣数": companion_count,
            "场数": battle_count,
            "每场秒数": status.seconds_per_battle,
            "开始时间": started_at.isoformat(),
            "结束时间": ends_at.isoformat(),
            "种子": seed,
            "战败敌人": defeated_total,
            "战报编号": list(battle_report_ids),
            "用户结果": normalized_results,
            "首战阵法": [
                {
                    "用户": plan.prepared.game_user_id,
                    "阵藏条目": plan.prepared.reserve_key,
                    "阵法编号": plan.prepared.formation_id,
                    "名称": plan.prepared.name,
                    "品级": plan.prepared.grade_id,
                }
                for plan in formation_plans
            ],
        }
        operations: list[DatabaseMutation] = [
            *(LocationMutation(value.game_user_id, value.xy, value.version,
                               value.space_type, value.space_id, check_only=True)
              for value in locations),
            StateMutation(owner, SESSION_STATE, session_id, session_value, 0)
        ]
        operations.extend(plan.mutation for plan in transition_plans)
        operations.extend(battle_medicine_operations)
        operations.extend(
            operation
            for game_user_id in participants
            for operation in inventory_plans[game_user_id].operations
        )
        for plan in formation_plans:
            operations.append(plan.operation)
        for game_user_id in participants:
            previous = await self._database.get(
                StateAddress(game_user_id, LATEST_STATE, LATEST_KEY)
            )
            operations.append(
                StateMutation(
                    game_user_id,
                    LATEST_STATE,
                    LATEST_KEY,
                    {"发起者": owner, "探险编号": session_id},
                    previous.version if previous else 0,
                )
            )
        operations.extend(
            StateMutation(
                owner,
                BATTLE_STATE,
                f"{session_id }:{index :02d}",
                value,
                0,
            )
            for index, value in enumerate(battle_values, start=1)
        )
        receipt = await self._commit_start(
            owner=owner, request_id=command.request_id, session_id=session_id,
            participants=participants, operations=operations,
            guard_operations=guard_operations, admission_guards=admission_guards,
        )
        return ExplorationStarted(
            session_id,
            location.location_name,
            len(participants),
            initial_unit_count,
            battle_count,
            started_at,
            ends_at,
            receipt.replayed,
            companion_count=companion_count,
            character_count=len(participants),
        )

    async def _start_location(
        self, participants: tuple[str, ...],
    ) -> tuple[tuple[PlayerLocation, ...], LocationView]:
        """读取开局位置并校验共址。提交时仍核对各参与者的位置版本。"""
        locations = await self._location.current_many(participants)
        if any(
            not self._location.same_place(locations[0], value)
            for value in locations[1:]
        ):
            raise ExplorationConflictError("参与用户必须位于同一空间和坐标")
        if locations[0].space_type != "地表":
            raise ExplorationConflictError("芥子空间内不能进行普通探险")
        location = self._world.locate(LocationQuery(xy=locations[0].xy))
        if not location.location_key or "探险" not in location.available_functions:
            raise ExplorationConflictError("当前位置不能进行普通探险")
        if not location.cultivator_tiers and not location.beast_tiers:
            raise ExplorationStateError("地点没有修士或灵兽阶级区间")

        return locations, location

    async def _commit_start(
        self, *, owner: str, request_id: str, session_id: str,
        participants: tuple[str, ...], operations: list[DatabaseMutation],
        guard_operations: tuple[DatabaseMutation, ...], admission_guards: list[StateMutation],
    ) -> TransactionReceipt:
        try:
            if any(not row.check_only for row in guard_operations):
                raise ValueError("活动上下文只接受只读守卫")
            operations.extend(row for row in guard_operations if not isinstance(row, StateMutation))
            operations = self._player_state.merge_guard(
                tuple(row for row in guard_operations if isinstance(row, StateMutation)), operations,
            )
            operations = self._player_state.merge_guard(admission_guards, operations)
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id=owner,
                    request_id=request_id,
                    business_type="普通探险开始",
                    operations=tuple(operations),
                    payload={"探险编号": session_id, "参与用户": list(participants)},
                )
            )
        except (StateConflictError, PlayerStateConflictError) as exc:
            raise ExplorationConflictError(str(exc)) from exc
        logger.info(
            "探险开局已提交 请求={} 探险={} 事务={} 回放={}",
            request_id, session_id, receipt.transaction_id, receipt.replayed,
        )
        return receipt

    async def progress(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> ExplorationProgress:
        ref = await self._session_for(game_user_id)
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        current = utc(now, label="时间", naive="reject")
        ends = parse_time(session.get("结束时间"), "探险.结束时间", _require_text, ExplorationStateError)
        total = _nonnegative_int(session.get("场数"), "探险.场数")
        unlocked = self._unlocked(session, current)
        battles = await self._battles(owner, session_id, unlocked)
        companion_count = _nonnegative_int(session.get("同行道侣数"), "探险.同行道侣数")
        if battles:
            detail = _require_mapping(battles[-1].get("用户明细"), "战斗.用户明细")
            alive_roles = []
            for raw in detail.values():
                per = _require_mapping(raw, "战斗.用户明细[用户]")
                roles = _require_mapping(per.get("状态快照"), "明细.状态快照")
                for raw_role in roles.values():
                    role = _require_mapping(raw_role, "明细.状态快照[角色]")
                    if role["存活"]:
                        alive_roles.append(role)
            surviving_users = sum(1 for value in alive_roles if not value.get("道侣"))
            surviving_companions = sum(1 for value in alive_roles if value.get("道侣"))
        else:
            surviving_users = len(
                _require_texts(session.get("参与用户"), "探险.参与用户")
            )
            surviving_companions = companion_count
        return ExplorationProgress(
            session_id=session_id,
            location_name=_require_text(session.get("地点"), "探险.地点"),
            unlocked_battles=unlocked,
            total_battles=total,
            remaining_seconds=max(0, math.ceil((ends - current).total_seconds())),
            ended=current >= ends,
            surviving_allies=surviving_users + surviving_companions,
            defeated_enemies=sum(
                _nonnegative_int(value.get("战败敌人"), "战斗.战败敌人")
                for value in battles
            ),
            spirit_stones=sum(
                _nonnegative_int(value.get("分配灵石"), "战斗.分配灵石")
                for value in battles
            ),
            item_quantity=sum(
                _nonnegative_int(value.get("分配物品"), "战斗.分配物品")
                for value in battles
            ),
            can_settle=_user_id(game_user_id) == owner,
            companion_count=companion_count,
            surviving_users=surviving_users,
            surviving_companions=surviving_companions,
            remaining_battles=max(0, total - unlocked),
        )

    async def lifecycle(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> ActivityLifecycle:
        """从持久化会话恢复统一生命周期视图。"""

        ref = await self._session_for(game_user_id, require_active=False)
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        settlement = await self._database.get(
            StateAddress(owner, SETTLEMENT_STATE, session_id)
        )
        return self._activity.view(
            ActivityFacts(
                activity_type="探险",
                activity_id=session_id,
                owner_id=owner,
                participant_user_ids=_require_texts(
                    session.get("参与用户"), "探险.参与用户"
                ),
                settlement_user_ids=(owner,),
                phase="settled" if settlement is not None else "running",
                started_at=parse_time(session.get("开始时间"), "探险.开始时间", _require_text, ExplorationStateError),
                ends_at=parse_time(session.get("结束时间"), "探险.结束时间", _require_text, ExplorationStateError),
                completed_at=(
                    parse_time(settlement.value.get("结算时间"), "探险.结算时间", _require_text, ExplorationStateError)
                    if settlement is not None
                    else None
                ),
                early_settlement=True,
            ),
            game_user_id,
            now=utc(now, label="时间", naive="reject"),
        )

    @replay_after_race()
    async def settle(
        self,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
        expected_session_id: str | None = None,
        battle_count: int | None = None,
    ) -> ExplorationSettlement:
        owner = _user_id(game_user_id)
        committed = await self._database.committed_transaction(owner, request_id)
        if committed is not None:
            if committed.receipt.business_type != "普通探险结算":
                raise ExplorationConflictError("请求编号已经用于其他操作")
            original_id = _require_text(committed.payload.get("探险编号"), "探险结算.探险编号")
            if expected_session_id is not None and original_id != expected_session_id:
                raise ExplorationConflictError("请求编号对应其他探险")
            original = await self._database.get(StateAddress(owner, SETTLEMENT_STATE, original_id))
            if original is None:
                raise ExplorationStateError("原探险结算记录不存在")
            logger.info(
                "探险结算回放 请求={} 探险={} 事务={}",
                request_id, original_id, committed.receipt.transaction_id,
            )
            return self._settlement(original_id, original.value, replayed=True)
        ref = await self._session_for(game_user_id, require_active=False)
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        if expected_session_id is not None and session_id != expected_session_id:
            raise ExplorationConflictError("当前探险已切换")
        existing = await self._database.get(
            StateAddress(owner, SETTLEMENT_STATE, session_id)
        )
        if existing is not None:
            if await self._same_settlement_request(owner, session_id, request_id):
                return self._settlement(session_id, existing.value, replayed=True)
            raise ExplorationNoActiveError("本次探险已经结算,当前没有进行中的探险")
        await self._require_active(game_user_id, session_id)
        if _user_id(game_user_id) != owner:
            raise ExplorationLeaderRequiredError("本次探险由领队统一结算")
        settled_at = utc(now, label="时间", naive="reject")
        ends_at = parse_time(session.get("结束时间"), "探险.结束时间", _require_text, ExplorationStateError)
        participants = _require_texts(session.get("参与用户"), "探险.参与用户")
        if battle_count is not None:
            total = _nonnegative_int(session.get("场数"), "探险.场数")
            if type(battle_count) is not int or not 1 <= battle_count <= total:
                raise ExplorationConflictError("探险结算场数超出本次会话")
            if battle_count < total:
                return await self._settle_early(
                    owner, session_id, session, participants, settled_at, request_id,
                    battle_count=battle_count,
                )
        elif settled_at < ends_at:
            return await self._settle_early(
                owner, session_id, session, participants, settled_at, request_id
            )
        user_values = _require_mapping(session.get("用户结果"), "探险.用户结果")
        settlement_plan = await self._plan_participant_settlements(
            user_values, participants, session_id
        )
        result_operations = settlement_plan.result_operations
        reward_operations = settlement_plan.reward_operations
        release_operations = settlement_plan.release_operations
        summaries = settlement_plan.summaries
        settlement_value = {
            "地点": session["地点"],
            "场数": session["场数"],
            "总场数": session["场数"],
            "提前结束": False,
            "战败敌人": session["战败敌人"],
            "参与用户": list(participants),
            "用户结果": summaries,
            "战报编号": [str(value) for value in (session.get("战报编号") or ())],
            "结算时间": settled_at.isoformat(),
        }
        plan = SettlementTransactionPlan(
            result_operations=tuple(result_operations),
            reward_operations=tuple(reward_operations),
            release_operations=tuple(release_operations),
            record_operations=(
                StateMutation(owner, SETTLEMENT_STATE, session_id, settlement_value, 0),
            ),
        )
        return await self._commit_settlement(
            plan, owner=owner, request_id=request_id, session_id=session_id, record=settlement_value,
        )

    async def report_is_unlocked(self, owner: str, report_id: str) -> bool:
        """已结算会话以实际结算场次为准，进行中的会话按正式进度解封。"""
        prefix, _, remainder = report_id.partition("-")
        session_id, _, _ = remainder.partition("-")
        if prefix != "explore" or not owner or not session_id:
            return False
        snapshots = await self._database.get_many((
            StateAddress(owner, SESSION_STATE, session_id),
            StateAddress(owner, SETTLEMENT_STATE, session_id),
        ))
        states = {snapshot.address.state_type: snapshot.value for snapshot in snapshots}
        if SETTLEMENT_STATE in states:
            return report_id in states[SETTLEMENT_STATE]["战报编号"]
        session = states.get(SESSION_STATE)
        if session is None:
            return False
        unlocked = self._unlocked(session, utc(None, label="时间", naive="reject"))
        return report_id in session["战报编号"][:unlocked]

    def _unlocked(self, session: Mapping[str, object], now: datetime) -> int:
        """按时间解锁的场次数：已过秒数 ÷ 每场秒数，封顶总场数（到点就是全部）。"""

        started = parse_time(session.get("开始时间"), "探险.开始时间", _require_text, ExplorationStateError)
        ends = parse_time(session.get("结束时间"), "探险.结束时间", _require_text, ExplorationStateError)
        total = _nonnegative_int(session.get("场数"), "探险.场数")
        seconds = _require_positive_int(session.get("每场秒数"), "探险.每场秒数")
        if now >= ends:
            return total
        elapsed = max(0, int((now - started).total_seconds()))
        return min(total, elapsed // seconds)

    def _prefix_results(
        self,
        battles: tuple[Mapping[str, object], ...],
        participants: tuple[str, ...],
        base: Mapping[str, object],
    ) -> dict[str, object]:
        """把前几场的**每人明细**聚成「用户结果」的形状（跑满时就是全量，与原路等价）。"""

        stones = {game_user_id: 0 for game_user_id in participants}
        drops: dict[str, dict[tuple[str, str], int]] = {
            game_user_id: {} for game_user_id in participants
        }
        weapons: dict[str, list[dict[str, object]]] = {
            game_user_id: [] for game_user_id in participants
        }
        characters: dict[str, dict[str, dict[str, object]]] = {
            game_user_id: {} for game_user_id in participants
        }
        for battle in battles:
            detail = _require_mapping(battle.get("用户明细") or {}, "战斗.用户明细")
            for game_user_id in participants:
                per = _require_mapping(
                    detail.get(game_user_id) or {}, "战斗.用户明细[用户]"
                )
                stones[game_user_id] += _nonnegative_int(per.get("灵石"), "明细.灵石")
                for key, quantity in _require_mapping(
                    per.get("掉落") or {}, "明细.掉落"
                ).items():
                    ref = parse_item_ref(str(key))
                    item_id, grade_id = ref.item, ref.grade
                    spot = (item_id, grade_id)
                    drops[game_user_id][spot] = drops[game_user_id].get(spot, 0) + int(
                        quantity
                    )
                weapons[game_user_id].extend(
                    _require_mapping(row, "明细.武器[]")
                    for row in _require_sequence(
                        per.get("武器") or (),
                        "明细.武器",
                        allow_empty=True,
                    )
                )
                snapshot = _require_mapping(per.get("状态快照") or {}, "明细.状态快照")
                if snapshot:
                    # 快照本身就是「累计到这一场为止」的，取最后一场的就是前缀的终局。
                    characters[game_user_id] = {
                        key: dict(value)
                        for key, value in snapshot.items()
                        if isinstance(value, Mapping)
                    }
        raw: dict[str, dict[str, object]] = {}
        for game_user_id in participants:
            template = _require_mapping(base.get(game_user_id) or {}, "用户结果[用户]")
            treasure = template.get("先天灵宝")
            if isinstance(treasure, Mapping) and "恢复增幅" in treasure and not any(
                record.get("人物已服恢复丹") for record in characters[game_user_id].values()
            ):
                treasure = None
            raw[game_user_id] = {
                "用户编号": game_user_id,
                "人物": str(template.get("人物") or ""),
                "角色": characters[game_user_id],
                "消耗": {},
                "掉落": drops[game_user_id],
                "武器": weapons[game_user_id],
                "灵石": stones[game_user_id],
                "先天灵宝": treasure,
            }
        return _normalize_user_results(raw, {})

    async def _settle_early(
        self,
        owner: str,
        session_id: str,
        session: Mapping[str, object],
        participants: tuple[str, ...],
        settled_at: datetime,
        request_id: str,
        *,
        battle_count: int | None = None,
    ) -> ExplorationSettlement:
        """**提前结束**：按「已经跑完的场次」发奖，没跑完的那几场不发。

        场次按时间解锁（已过秒数 ÷ 每场秒数），所以「满足轮次的还是照发」；
        一场都没跑完就什么都不发，只把人从探险状态里放出来——随时能停，也不留刷奖励的口子。
        """

        total = _nonnegative_int(session.get("场数"), "探险.场数")
        unlocked = (
            battle_count
            if battle_count is not None
            else self._unlocked(session, settled_at)
        )
        unlocked = max(0, min(total, unlocked))
        result: list[StateMutation] = []
        reward: list[StateMutation] = []
        summaries: list[dict[str, object]] = []
        defeated = 0
        opening_results = _require_mapping(session.get("用户结果"), "探险.用户结果")
        if unlocked:
            battles = await self._battles(owner, session_id, unlocked)
            values = self._prefix_results(battles, participants, opening_results)
            settlement_plan = await self._plan_participant_settlements(
                values, participants, session_id
            )
            result = settlement_plan.result_operations
            reward = settlement_plan.reward_operations
            summaries = settlement_plan.summaries
            defeated = sum(
                _nonnegative_int(battle.get("战败敌人"), "战斗.战败敌人")
                for battle in battles
            )
        else:
            # 一场都没跑完：写一条**零变化**的角色结算（结算事务要求必须有结果写入）。
            for participant in participants:
                profile = await self._character.profile(participant, include_collections=False)
                resources = dict(profile.resources)
                zero = await self._character.plan_battle_settlement(
                    participant,
                    health=float(resources.get("血气", 0)),
                    soul=float(resources.get("神魂", 0)),
                    spirit=float(resources.get("精神", 0)),
                    spirit_stones_delta=0,
                    weapon_experience=0,
                )
                result.extend(zero.operations)
                opening = _require_mapping(opening_results.get(participant), "用户结果[用户]")
                summaries.append({
                    "用户编号": participant,
                    "人物": opening["人物"],
                    "角色": [],
                    "掉落": [],
                    "武器": [],
                    "灵石": 0,
                })
        for summary in summaries:
            opening = _require_mapping(opening_results.get(summary["用户编号"]), "用户结果[用户]")
            summary["消耗"] = opening["消耗"]
        release: list[StateMutation] = []
        for participant in participants:
            release.append(
                (await self._player_state.plan_finish_behavior(participant)).mutation
            )
        record = {
            "地点": session["地点"],
            "场数": unlocked,
            "总场数": total,
            "战败敌人": defeated,
            "参与用户": list(participants),
            "用户结果": [materialize(value) for value in summaries],
            "战报编号": [
                str(value) for value in (session.get("战报编号") or ())[:unlocked]
            ],
            "结算时间": settled_at.isoformat(),
            "提前结束": True,
        }
        plan = SettlementTransactionPlan(
            result_operations=tuple(result),
            reward_operations=tuple(reward),
            release_operations=tuple(release),
            record_operations=(
                StateMutation(owner, SETTLEMENT_STATE, session_id, record, 0),
            ),
        )
        return await self._commit_settlement(
            plan, owner=owner, request_id=request_id, session_id=session_id, record=record,
        )

    async def _commit_settlement(
        self, plan: SettlementTransactionPlan, *, owner: str, request_id: str,
        session_id: str, record: Mapping[str, object],
    ) -> ExplorationSettlement:
        try:
            receipt = await self._database.commit(
                plan.command(
                    game_user_id=owner,
                    request_id=request_id,
                    business_type="普通探险结算",
                    payload={"探险编号": session_id},
                )
            )
        except StateConflictError as exc:
            raise ExplorationConflictError(str(exc)) from exc
        logger.info(
            "探险结算已提交 请求={} 探险={} 事务={} 回放={}",
            request_id, session_id, receipt.transaction_id, receipt.replayed,
        )
        return self._settlement(session_id, record, replayed=receipt.replayed)

    async def _plan_participant_settlements(
        self,
        user_values: Mapping[str, object],
        participants: tuple[str, ...],
        session_id: str,
    ) -> ExplorationSettlementPlan:
        """逐位参与者算结果与奖励：只往四个清单里追加，不改别处。""",

        result_operations: list[StateMutation] = []
        reward_operations: list[StateMutation] = []
        release_operations: list[StateMutation] = []
        summaries: list[dict[str, object]] = []
        for participant in participants:
            value = _require_mapping(
                user_values.get(participant), f"用户结果.{participant }"
            )
            characters = _require_sequence(
                value.get("角色"), f"用户结果.{participant }.角色"
            )
            player = next(
                _require_mapping(raw, "角色")
                for raw in characters
                if not bool(_require_mapping(raw, "角色").get("道侣"))
            )
            weapon_rows = tuple(
                (
                    _require_text(row.get("编号"), "武器.编号"),
                    _require_text(row.get("器阶"), "武器.器阶"),
                    _require_positive_int(row.get("等级"), "武器.等级"),
                )
                for row in (
                    _require_mapping(item, "用户.武器[]")
                    for item in _require_sequence(
                        value.get("武器"), "用户.武器", allow_empty=True
                    )
                )
            )
            player_plan = await self._character.plan_battle_delta(
                participant,
                health_delta=_require_number(player.get("血气"), "人物.血气")
                - _require_number(player.get("初始血气"), "人物.初始血气"),
                soul_delta=_require_number(player.get("神魂"), "人物.神魂")
                - _require_number(player.get("初始神魂"), "人物.初始神魂"),
                spirit_delta=_require_number(player.get("精神"), "人物.精神")
                - _require_number(player.get("初始精神"), "人物.初始精神"),
                spirit_stones_delta=_nonnegative_int(value.get("灵石"), "用户.灵石"),
                weapon_experience=_nonnegative_int(
                    player.get("武器经验"), "人物.武器经验"
                ),
                weapon_drops=weapon_rows,
            )
            result_operations.extend(player_plan.operations)
            player_injury = self._injury.restore(
                _require_mapping(player.get("伤势"), "人物.伤势"),
                game_user_id=participant,
                subject_key=_require_text(player.get("主体"), "人物.伤势主体"),
                version=_nonnegative_int(player.get("伤势版本"), "人物.伤势版本"),
            )
            if player_injury.entries or player_injury.version:
                result_operations.append(
                    self._injury.settlement_mutation(player_injury)
                )
            companion = next(
                (
                    _require_mapping(raw, "角色")
                    for raw in characters
                    if bool(_require_mapping(raw, "角色").get("道侣"))
                ),
                None,
            )
            if companion is not None:
                companion_plan = await self._companion.plan_battle_delta(
                    participant,
                    health_delta=_require_number(companion.get("血气"), "道侣.血气")
                    - _require_number(companion.get("初始血气"), "道侣.初始血气"),
                    soul_delta=_require_number(companion.get("神魂"), "道侣.神魂")
                    - _require_number(companion.get("初始神魂"), "道侣.初始神魂"),
                    spirit_delta=_require_number(companion.get("精神"), "道侣.精神")
                    - _require_number(companion.get("初始精神"), "道侣.初始精神"),
                    weapon_experience=_nonnegative_int(
                        companion.get("武器经验"), "道侣.武器经验"
                    ),
                )
                result_operations.append(companion_plan.operation)
                companion_injury = self._injury.restore(
                    _require_mapping(companion.get("伤势"), "道侣.伤势"),
                    game_user_id=participant,
                    subject_key=_require_text(companion.get("主体"), "道侣.伤势主体"),
                    version=_nonnegative_int(
                        companion.get("伤势版本"), "道侣.伤势版本"
                    ),
                )
                if companion_injury.entries or companion_injury.version:
                    result_operations.append(
                        self._injury.settlement_mutation(companion_injury)
                    )
            inventory: list[InventoryAdjustment] = []
            cards: list[CultivationAcquisition] = []
            for row in _require_sequence(value.get("掉落"), "用户.掉落", allow_empty=True):
                item_id, grade_id, quantity = _item_tuple(row)
                category = self._reward_card_categories.get(item_id)
                if category:
                    cards.extend(CultivationAcquisition(category, item_id, grade_id) for _ in range(quantity))
                else:
                    inventory.append(InventoryAdjustment(item_id, grade_id, quantity))
            summary = materialize(value)
            if inventory:
                planned = await self._asset.plan_inventory_changes(participant, inventory)
                reward_operations.extend(planned.operations)
            if cards:
                acquired = await self._asset.plan_cultivation_acquisitions(participant, cards)
                reward_operations.extend(acquired.operations)
                summary["构筑取得"] = [
                    {"编号": result.content_id, "品级": result.grade.grade_id, "结果": result.outcome}
                    for result in acquired.results
                ]
            release_operations.append(
                (await self._player_state.plan_finish_behavior(participant)).mutation
            )
            summaries.append(summary)

        return ExplorationSettlementPlan(
            tuple(result_operations),
            tuple(reward_operations),
            tuple(release_operations),
            tuple(summaries),
        )

    async def committed_start(self, game_user_id: str, request_id: str) -> ExplorationStarted | None:
        self._require_initialized()
        return await self._start_replay(_user_id(game_user_id), request_id)

    async def _start_replay(
        self, owner: str, request_id: str, requested_participants: tuple[str, ...] | None = None,
        seed: int | None = None, started_at: datetime | None = None,
        *, single_battle: bool | None = None,
    ) -> ExplorationStarted | None:
        committed = await self._database.committed_transaction(owner, request_id)
        if committed is None:
            return None
        if committed.receipt.business_type != "普通探险开始":
            raise ExplorationConflictError("请求编号已经用于其他操作")
        session_id = _require_text(committed.payload["探险编号"], "探险编号")
        session = await self._database.get(StateAddress(owner, SESSION_STATE, session_id))
        if session is None or session.value["开始请求"] != request_id or session.value["发起者"] != owner:
            raise ExplorationConflictError("探险开始回执与会话不一致")
        raw = session.value
        participants = _require_texts(raw.get("参与用户"), "探险.参与用户")
        if ((requested_participants is not None and requested_participants != participants)
                or (single_battle is not None and "单场探险" in raw
                    and single_battle != raw["单场探险"])
                or (seed is not None and seed != raw["种子"])
                or (started_at is not None
                    and utc(started_at, label="时间", naive="reject")
                    != parse_time(raw["开始时间"], "探险.开始时间",
                                  _require_text, ExplorationStateError))):
            raise ExplorationConflictError("请求编号已经用于其他探险参数")
        logger.info(
            "探险开局回放 请求={} 探险={} 事务={}",
            request_id, session_id, committed.receipt.transaction_id,
        )
        units = _require_positive_int(raw.get("初始正式单位数"), "初始正式单位数")
        return ExplorationStarted(
            session_id,
            _require_text(raw.get("地点"), "探险.地点"),
            len(participants),
            units,
            _nonnegative_int(raw.get("场数"), "探险.场数"),
            parse_time(raw.get("开始时间"), "探险.开始时间", _require_text, ExplorationStateError),
            parse_time(raw.get("结束时间"), "探险.结束时间", _require_text, ExplorationStateError),
            True,
            companion_count=_nonnegative_int(raw.get("同行道侣数"), "探险.同行道侣数"),
            character_count=len(participants),
        )

    async def _same_settlement_request(
        self, owner: str, session_id: str, request_id: str
    ) -> bool:
        committed = await self._database.committed_transaction(owner, request_id)
        if committed is None:
            return False
        return (
            committed.receipt.business_type == "普通探险结算"
            and str(committed.payload.get("探险编号") or "") == session_id
        )

    async def _session_for(
        self, game_user_id: str, *, require_active: bool = True
    ) -> ExplorationSession:
        owner, session_id = await self._latest(game_user_id)
        snapshot = await self._database.get(
            StateAddress(owner, SESSION_STATE, session_id)
        )
        if snapshot is None:
            raise ExplorationStateError("探险会话不存在")
        if require_active:
            await self._require_active(game_user_id, session_id)
        return ExplorationSession(owner, session_id, snapshot.value)

    async def _require_active(self, game_user_id: str, session_id: str) -> None:
        behavior = await self._exploration_behavior(game_user_id)
        if behavior is None:
            raise ExplorationNoActiveError("当前没有进行中的探险")
        if behavior.context.get("探险编号") != session_id:
            raise ExplorationStateError("当前行为与最近探险不一致")

    async def _exploration_behavior(self, game_user_id: str) -> StateSlot | None:
        state = await self._player_state.current(_user_id(game_user_id))
        behavior = state.states.get("行为") if state is not None else None
        return behavior if behavior is not None and behavior.state_id == self._state_id else None

    async def _latest(self, game_user_id: str) -> tuple[str, str]:
        snapshot = await self._database.get(
            StateAddress(_user_id(game_user_id), LATEST_STATE, LATEST_KEY)
        )
        if snapshot is None:
            if await self._exploration_behavior(game_user_id) is not None:
                raise ExplorationStateError("探险中缺少最近探险记录")
            raise ExplorationNoActiveError("当前没有可查看的探险")
        value = _require_mapping(snapshot.value, "最近探险")
        return (
            _require_text(value.get("发起者"), "最近探险.发起者"),
            _require_text(value.get("探险编号"), "最近探险.探险编号"),
        )

    async def _battles(
        self, owner: str, session_id: str, count: int
    ) -> tuple[Mapping[str, object], ...]:
        snapshots = await self._database.get_many(
            tuple(
                StateAddress(owner, BATTLE_STATE, f"{session_id }:{index :02d}")
                for index in range(1, count + 1)
            )
        )
        if len(snapshots) != count:
            raise ExplorationStateError("探险逐场记录不完整")
        return tuple(snapshot.value for snapshot in snapshots)

    def _settlement(
        self,
        session_id: str,
        value: Mapping[str, object],
        *,
        replayed: bool,
    ) -> ExplorationSettlement:
        battle_count = _nonnegative_int(value.get("场数"), "结算.场数")
        early = bool(value.get("提前结束"))
        users = tuple(
            _user_summary(
                _require_mapping(raw, "结算.用户结果[]"),
                allow_empty_characters=early and battle_count == 0,
            )
            for raw in _require_sequence(
                value.get("用户结果"), "结算.用户结果", allow_empty=True
            )
        )
        total_battles = _nonnegative_int(
            value.get("总场数"), "结算.总场数"
        )
        # 按关键字传递结算字段，明确提前结束标记与总场数的对应关系。
        return ExplorationSettlement(
            session_id=session_id,
            location_name=_require_text(value.get("地点"), "结算.地点"),
            battle_count=battle_count,
            defeated_enemies=_nonnegative_int(value.get("战败敌人"), "结算.战败敌人"),
            participant_count=len(users),
            total_spirit_stones=sum(user.spirit_stones for user in users),
            total_item_quantity=sum(
                quantity for user in users for _, _, quantity in user.drops
            ),
            users=users,
            settled_at=parse_time(value.get("结算时间"), "结算.结算时间", _require_text, ExplorationStateError),
            replayed=replayed,
            early=early,
            total_battles=total_battles,
            remaining_battles=max(0, total_battles - battle_count),
            battle_report_ids=(
                ()
                if value.get("战报编号") is None
                else tuple(
                    _require_text(raw, "结算.战报编号[]")
                    for raw in _require_sequence(
                        value.get("战报编号"), "结算.战报编号", allow_empty=True
                    )
                )
            ),
        )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("探险核心尚未初始化")


def _attach_inventory(
    combatants: Sequence[CombatantSpec],
    inventory: Mapping[str, Mapping[str, int]],
    threshold: float,
) -> list[CombatantSpec]:
    seen: set[str] = set()
    result: list[CombatantSpec] = []
    for value in combatants:
        owner = value.inventory_owner_id
        current = inventory.get(owner, {}) if owner not in seen else {}
        seen.add(owner)
        result.append(
            replace(
                value,
                inventory=current,
                medicine_threshold=threshold,
                statuses=(),
                prepared_statuses=value.prepared_statuses,
                cooldowns={},
                shield=0,
                skill_cursor=0,
            )
        )
    return result


def _medicine_definitions(
    values: Mapping[str, tuple[RecoveryMedicineStack, ...]],
) -> tuple[CombatMedicineSpec, ...]:
    result: dict[str, CombatMedicineSpec] = {}
    for game_user_id, stacks in values.items():
        for stack in stacks:
            owner_stack_key = _owner_stack_key(game_user_id, stack.stack_key)
            definition = CombatMedicineSpec(
                owner_stack_key,
                stack.medicine_id,
                stack.grade_id,
                stack.recovery_percentages,
                stack.grade_order,
            )
            previous = result.get(owner_stack_key)
            if previous is not None and previous != definition:
                raise ExplorationStateError("相同丹药堆叠键对应了不同恢复定义")
            result[owner_stack_key] = definition
    return tuple(result.values())


def _carried_medicine_definitions(
    definitions: Sequence[CombatMedicineSpec],
    combatants: Sequence[CombatantSpec],
) -> tuple[CombatMedicineSpec, ...]:
    carried = {
        stack_key
        for combatant in combatants
        for stack_key, quantity in combatant.inventory.items()
        if quantity > 0
    }
    return tuple(value for value in definitions if value.stack_key in carried)


def _party_groups(
    groups: Sequence[CombatGroupSpec], party_ids: set[str]
) -> tuple[CombatGroupSpec, ...]:
    """每场战斗的编组契约保留整支正式队伍，包括已经阵亡的成员。

    阵亡者仍然属于本场队伍，只是不行动、不计胜负；编组引用必须完整，
    否则死亡成员会在下一场丢失，复活目标也就不存在了。
    """

    party_groups: list[CombatGroupSpec] = []
    for group in groups:
        members = tuple(value for value in group.member_ids if value in party_ids)
        if not members:
            continue
        primaries = tuple(value for value in group.primary_ids if value in party_ids)
        party_groups.append(
            CombatGroupSpec(
                combat_group_id=group.combat_group_id,
                member_ids=members,
                primary_ids=primaries or members,
            )
        )
    return tuple(party_groups)


def _battle_value(
    session_id: str,
    index: int,
    defeated: Sequence[EnemyInstance],
    allocations: Mapping[str, PlayerLoot],
) -> dict[str, object]:
    """只保存逐场结算依据；完整战斗展示由临时战报库保存。"""
    return {
        "探险编号": session_id,
        "场次": index,
        "战败敌人": len(defeated),
        "分配灵石": sum(value.spirit_stones for value in allocations.values()),
        "分配物品": sum(value.items.total() for value in allocations.values()),
    }


def _initial_resource(value: CombatantSpec, resource: str) -> float:
    current = {
        "血气": value.health,
        "精神": value.spirit,
        "神魂": value.soul,
    }.get(resource)
    if current is not None:
        return float(current)
    return float(value.attributes.get(f"{resource }上限", 0))


def _normalize_user_results(
    values: Mapping[str, Mapping[str, object]],
    current: Mapping[str, CombatantSpec],
) -> dict[str, object]:
    result: dict[str, object] = {}
    for game_user_id, raw in values.items():
        characters = raw["角色"]
        for combatant_id, record in characters.items():
            if "血气" not in record:
                combatant = current.get(combatant_id)
                record["血气"] = float(combatant.health or 0) if combatant else 0
                record["精神"] = float(combatant.spirit or 0) if combatant else 0
                record["神魂"] = float(combatant.soul or 0) if combatant else 0
                record["存活"] = bool(
                    combatant
                    and (combatant.health or 0) > 0
                    and (combatant.soul or 0) > 0
                )
        result[game_user_id] = {
            "用户编号": game_user_id,
            "人物": raw["人物"],
            "角色": list(characters.values()),
            "消耗": _stack_rows(raw["消耗"]),
            "掉落": _drop_rows(raw["掉落"]),
            "武器": [dict(row) for row in raw.get("武器") or ()],
            "灵石": int(raw["灵石"]),
            "先天灵宝": raw.get("先天灵宝"),
        }
    return result


def _apply_treasure_reward(
    raw: Mapping[str, object], data: JsonDataService, asset: AssetService
) -> None:
    if not isinstance(raw, dict):
        raise ExplorationStateError("探险用户预计算结果必须可写")
    snapshot_value = raw.get("灵宝快照")
    if snapshot_value is None:
        return
    snapshot = _require_mapping(snapshot_value, "探险.灵宝快照")
    node = _require_text(snapshot.get("节点"), "探险.灵宝快照.节点")
    ability = _require_text(snapshot.get("能力"), "探险.灵宝快照.能力")
    values = _require_mapping(snapshot.get("数值"), "探险.灵宝快照.数值")
    effect: dict[str, object] = {}
    drops = raw.get("掉落")
    if not isinstance(drops, Counter):
        raise ExplorationStateError("探险预计算掉落必须是计数器")
    if node == "探险奖励分配" and ability == "最低品战利品升品":
        stack_items = set(data.entities("基础物品")) | set(data.entities("丹药"))
        candidates = sorted(
            (
                (item_id, grade_id)
                for (item_id, grade_id), quantity in drops.items()
                if quantity > 0
                and item_id in stack_items
                and grade_id
                and asset.grade(grade_id).order < asset.grade("05").order
            ),
            key=lambda key: (asset.grade(key[1]).order, key[0]),
        )
        if candidates:
            item_id, grade_id = candidates[0]
            next_grade_id = f"{int (grade_id )+1 :02d}"
            drops[(item_id, grade_id)] -= 1
            drops[(item_id, next_grade_id)] += int(values["数量"])
            item_name, _ = asset.inventory_names(item_id, grade_id)
            effect = {
                "物品名称": item_name,
                "原品级": asset.grade(grade_id).name,
                "升后品级": asset.grade(next_grade_id).name,
            }
    elif node == "探险奖励分配" and ability == "增加兽宝":
        beast_items = data.number_category_members("兽宝")
        candidates = sorted(
            (
                (item_id, grade_id)
                for (item_id, grade_id), quantity in drops.items()
                if quantity > 0
                and item_id in beast_items
            ),
            key=lambda key: (asset.grade(key[1]).order, key[0]),
        )
        if candidates:
            item_id, grade_id = candidates[0]
            quantity = int(values["数量"])
            drops[(item_id, grade_id)] += quantity
            item_name = str(data.entity("基础物品", item_id).get("名称") or item_id)
            effect = {
                "物品名称": item_name,
                "原品级": asset.grade(grade_id).name,
                "额外数量": quantity,
            }
    elif node == "恢复丹生效" and ability == "提高恢复量" and any(
        record.get("人物已服恢复丹") for record in raw["角色"].values()
    ):
        effect = {"恢复增幅": float(values["比例"])}
    if effect:
        raw["先天灵宝"] = {
            "编号": _require_text(snapshot.get("编号"), "探险.灵宝快照.编号"),
            "名称": _require_text(snapshot.get("名称"), "探险.灵宝快照.名称"),
            "权柄": _require_text(snapshot.get("权柄"), "探险.灵宝快照.权柄"),
            **effect,
        }


def _consumption_adjustments(
    medicines: Mapping[str, tuple[RecoveryMedicineStack, ...]],
    remaining: Mapping[str, Mapping[str, int]],
) -> dict[str, tuple[tuple[str, str, int], ...]]:
    result: dict[str, tuple[tuple[str, str, int], ...]] = {}
    for game_user_id, stacks in medicines.items():
        consumed = []
        for stack in stacks:
            quantity = stack.quantity - int(
                remaining[game_user_id].get(
                    _owner_stack_key(game_user_id, stack.stack_key), 0
                )
            )
            if quantity > 0:
                consumed.append((stack.medicine_id, stack.grade_id, quantity))
        result[game_user_id] = tuple(consumed)
    return result


def _stack_rows(values: Mapping[str, int]) -> list[dict[str, object]]:
    normalized: Counter[str] = Counter()
    for stack_key, quantity in values.items():
        normalized[_base_stack_key(stack_key)] += quantity
    result = []
    for stack_key, quantity in sorted(normalized.items()):
        ref = parse_item_ref(str(stack_key))
        item_id, grade_id = ref.item, ref.grade
        result.append({"编号": item_id, "品级": grade_id, "数量": quantity})
    return result


def _owner_stack_key(game_user_id: str, stack_key: str) -> str:
    return f"{stack_key }|{game_user_id }"


def _base_stack_key(stack_key: str) -> str:
    return stack_key.split("|", 1)[0]


def _drop_rows(values: Mapping[tuple[str, str], int]) -> list[dict[str, object]]:
    return [
        {"编号": item_id, "品级": grade_id, "数量": quantity}
        for (item_id, grade_id), quantity in sorted(values.items())
        if quantity > 0
    ]


def _user_summary(
    value: Mapping[str, object], *, allow_empty_characters: bool,
) -> ExplorationUserSummary:
    characters = tuple(
        ExplorationCharacterSummary(
            _require_text(raw.get("名称"), "角色.名称"),
            bool(raw.get("道侣")),
            float(_require_number(raw.get("血气"), "角色.血气")),
            float(_require_number(raw.get("精神"), "角色.精神")),
            float(_require_number(raw.get("神魂", 0), "角色.神魂")),
            bool(raw.get("存活")),
            _nonnegative_int(raw.get("武器经验"), "角色.武器经验"),
            tuple(
                InjuryStackChange(
                    _require_text(change.get("编号"), "角色.伤势变化.编号"),
                    _require_text(change.get("名称"), "角色.伤势变化.名称"),
                    _nonnegative_int(change.get("原层数"), "角色.伤势变化.原层数"),
                    _nonnegative_int(change.get("现层数"), "角色.伤势变化.现层数"),
                )
                for change in (
                    _require_mapping(item, "角色.伤势变化[]")
                    for item in _require_sequence(
                        raw.get("伤势变化", ()), "角色.伤势变化", allow_empty=True
                    )
                )
            ),
            tuple(
                InjuryStack(
                    _require_text(injury.get("编号"), "角色.剩余伤势.编号"),
                    _require_text(injury.get("名称"), "角色.剩余伤势.名称"),
                    _require_positive_int(injury.get("层数"), "角色.剩余伤势.层数"),
                )
                for injury in (
                    _require_mapping(item, "角色.剩余伤势[]")
                    for item in _require_sequence(
                        raw.get("剩余伤势", ()), "角色.剩余伤势", allow_empty=True
                    )
                )
            ),
            health_max=float(_require_number(raw.get("血气上限", 0), "角色.血气上限")),
            spirit_max=float(_require_number(raw.get("精神上限", 0), "角色.精神上限")),
            soul_max=float(_require_number(raw.get("神魂上限", 0), "角色.神魂上限")),
        )
        for raw in (
            _require_mapping(item, "角色[]")
            for item in _require_sequence(
                value.get("角色"), "用户.角色", allow_empty=allow_empty_characters
            )
        )
    )
    return ExplorationUserSummary(
        _require_text(value.get("用户编号"), "用户.用户编号"),
        _require_text(value.get("人物"), "用户.人物"),
        characters,
        tuple(
            _item_tuple(item)
            for item in _require_sequence(
                value.get("消耗"), "用户.消耗", allow_empty=True
            )
        ),
        tuple(
            _item_tuple(item)
            for item in _require_sequence(
                value.get("掉落"), "用户.掉落", allow_empty=True
            )
        ),
        _nonnegative_int(value.get("灵石"), "用户.灵石"),
        _payload_activation(value.get("先天灵宝")),
        tuple(
            (
                _require_text(row.get("编号"), "武器.编号"),
                _require_text(row.get("器阶"), "武器.器阶"),
                _require_positive_int(row.get("等级"), "武器.等级"),
            )
            for row in (
                _require_mapping(item, "用户.武器[]")
                for item in _require_sequence(
                    value.get("武器"), "用户.武器", allow_empty=True
                )
            )
        ),
        card_acquisitions=tuple(
            (
                _require_text(row.get("编号"), "构筑取得.编号"),
                _require_text(row.get("品级"), "构筑取得.品级"),
                _require_text(row.get("结果"), "构筑取得.结果"),
            )
            for row in (
                _require_mapping(item, "构筑取得[]")
                for item in _require_sequence(value.get("构筑取得", ()), "用户.构筑取得", allow_empty=True)
            )
        ),
    )


def _payload_activation(value: object) -> ExplorationTreasure | None:
    if value is None:
        return None
    raw = _require_mapping(value, "探险结算.先天灵宝")
    identity = (
        _require_text(raw.get("编号"), "探险结算.先天灵宝.编号"),
        _require_text(raw.get("名称"), "探险结算.先天灵宝.名称"),
    )
    _require_text(raw.get("权柄"), "探险结算.先天灵宝.权柄")
    if "结果" in raw:
        return ExplorationTreasure(
            *identity, historical_summary=_require_text(raw["结果"], "探险结算.先天灵宝.结果"),
        )
    if "恢复增幅" in raw:
        return ExplorationTreasure(
            *identity, recovery_ratio=float(_require_number(raw["恢复增幅"], "探险结算.先天灵宝.恢复增幅")),
        )
    item_name = _require_text(raw.get("物品名称"), "探险结算.先天灵宝.物品名称")
    grade = _require_text(raw.get("原品级"), "探险结算.先天灵宝.原品级")
    if "升后品级" in raw:
        return ExplorationTreasure(
            *identity, item_name=item_name, item_grade=grade,
            upgraded_grade=_require_text(raw["升后品级"], "探险结算.先天灵宝.升后品级"),
        )
    return ExplorationTreasure(
        *identity, item_name=item_name, item_grade=grade,
        extra_quantity=_require_positive_int(raw.get("额外数量"), "探险结算.先天灵宝.额外数量"),
    )


def _item_tuple(value: object) -> tuple[str, str, int]:
    raw = _require_mapping(value, "基础物品")
    return (
        _require_text(raw.get("编号"), "物品.编号"),
        _require_text(raw.get("品级"), "物品.品级"),
        _require_positive_int(raw.get("数量"), "物品.数量"),
    )


def _participants(owner: str, values: tuple[str, ...], maximum: int) -> tuple[str, ...]:
    return participants(owner, values, maximum, "探险", _user_id)


def _stable_seed(game_user_id: str, request_id: str) -> int:
    return int.from_bytes(
        hashlib.sha256(f"{game_user_id }\0{request_id }".encode()).digest()[:8], "big"
    )


def _require_mapping(value: object, label: str) -> Mapping[str, object]:
    return require_mapping(value, label, error=ExplorationStateError)


def _require_sequence(
    value: object, label: str, *, allow_empty: bool = False
) -> tuple[object, ...]:
    return sequence(value, label, ExplorationStateError, allow_empty=allow_empty)


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    return tuple(
        _require_text(item, f"{label }[]") for item in _require_sequence(value, label)
    )


def _require_text(value: object, label: str) -> str:
    return strict_text(value, label, error=ExplorationStateError)


def _user_id(value: object) -> str:
    """取有效的 user_id：非空文本（去空白），否则抛 ValueError。逻辑在 data/fields.py 一份。"""
    return nonempty_text(value, "game_user_id", error=ValueError)


def _require_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=ExplorationStateError)


def _nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=ExplorationStateError)


def _require_number(value: object, label: str) -> int | float:
    return number(value, label, error=ExplorationStateError, preserve=True)


__all__ = [
    "BATTLE_STATE",
    "LATEST_STATE",
    "SESSION_STATE",
    "SETTLEMENT_STATE",
    "ExplorationService",
]
