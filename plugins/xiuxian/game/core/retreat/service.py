"""预计算、按整轮解封并原子结算多人闭关。

双份设定：本注释 + 文档/设计/基础玩法规则.md。
提前出关按已经完整完成的轮数向下结算。
"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

import hashlib
import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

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
from plugins.xiuxian.game.core.asset import AssetService, CultivationAcquisition
from plugins.xiuxian.game.core.astral import AstralService
from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.companion import CompanionService
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    number,
    require_mapping,
    nonempty_text,
    nonnegative_int,
    positive_int,
)
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    DatabaseMutation,
    LocationMutation,
    IdempotencyConflictError,
    SettlementTransactionPlan,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.growth import UnitResources
from plugins.xiuxian.game.core.injury import (
    PLAYER_KEY, InjuryChange, InjuryService, InjuryStack, InjuryStackChange, companion_subject,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureService,
)
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.player_state import (
    PlayerStateConflictError, PlayerStateService, StateSlot, StateTransitionCommand,
)
from plugins.xiuxian.game.core.pool import ALLOW_REPEATS, PoolRequest, PoolService
from plugins.xiuxian.game.core.world import LocationQuery, WorldService

from .contracts import (
    RetreatSession,
    RetreatCharacterSummary,
    RetreatConflictError,
    RetreatInsight,
    RetreatLeaderRequiredError,
    RetreatProgress,
    RetreatSettlement,
    RetreatStartCommand,
    RetreatStarted,
    RetreatStateError,
    RetreatInactiveError,
    RetreatStatus,
    RetreatUserSummary,
    RetreatTreasure,
)
from plugins.xiuxian.game.core.data import boolean

SESSION_STATE = "retreat_session"
LATEST_STATE = "retreat_latest"
SETTLEMENT_STATE = "retreat_settlement"
LATEST_KEY = "main"

ACTIVITY_RETENTION = ActivityRetention(
    (SESSION_STATE, SETTLEMENT_STATE), ((LATEST_STATE, LATEST_KEY),), "闭关编号",
)


@dataclass(frozen=True)
class _SettlementDraft:
    """一次闭关出关时，两位计划助手共享的输入量与四处要攒的结果表。"""

    participants: tuple[str, ...]
    raw_results: Mapping[str, object]
    completed: int
    recovery_rounds: float
    spirit_rounds: float
    soul_rounds: float
    result_operations: list[StateMutation] = field(default_factory=list)
    reward_operations: list[StateMutation] = field(default_factory=list)
    release_operations: list[StateMutation] = field(default_factory=list)
    summaries: list[dict[str, object]] = field(default_factory=list)


@dataclass(frozen=True)
class _RetreatDraft:
    """一次闭关开始里，逐位参与者那一段要用的全部输入。"""

    command: RetreatStartCommand
    owner: str
    participants: tuple[str, ...]
    session_id: str
    source: Mapping[str, object]
    transitions: Mapping[str, object]
    user_results: dict[str, object]
    experience_rate: float

    treasure_guards: list[StateMutation] = field(default_factory=list)
    admission_guards: list[StateMutation] = field(default_factory=list)


class RetreatService:
    """拥有闭关会话、预计算结果和最终结算的唯一核心边界。"""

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
        pool: PoolService,
        activity: ActivityLifecycleService,
        injury: InjuryService,
        innate_treasure: InnateTreasureService,
        astral: AstralService,
    ) -> None:
        self._data = data
        self._database = database
        self._world = world
        self._location = location
        self._character = character
        self._companion = companion
        self._asset = asset
        self._player_state = player_state
        self._pool = pool
        self._activity = activity
        self._injury = injury
        self._innate_treasure = innate_treasure
        self._astral = astral
        self._initialized = False
        self._rules: Mapping[str, object] = {}
        self._maximum_participants = 0
        self._state_id = ""
        self._experience_base = 0
        self._experience_per_level = 0
        self._health_ratio = 0.0
        self._spirit_ratio = 0.0
        self._soul_ratio = 0.0
        self._active_seconds = 0

    def initialize(self) -> RetreatStatus:
        if self._initialized:
            raise RuntimeError("闭关核心已经初始化")
        if not self._activity.status().initialized:
            raise RuntimeError("异步玩法生命周期核心必须先于闭关核心启动")
        if not self._injury.status().initialized:
            raise RuntimeError("长期伤势核心必须先于闭关核心启动")
        if not self._innate_treasure.status().initialized:
            raise RuntimeError("先天灵宝核心必须先于闭关核心启动")
        if not self._astral.status().initialized:
            raise RuntimeError("航道核心必须先于闭关核心启动")
        rules = self._data.dataset("玩法规则").get("闭关")
        self._rules = _require_mapping(rules, "玩法/闭关/规则/闭关.json")
        seconds = _require_positive_int(
            self._rules.get("托管单位秒数", self._rules.get("每轮秒数")),
            "闭关.托管单位秒数",
        )
        maximum = _require_positive_int(
            self._rules.get("最多单位数", self._rules.get("最多轮数")),
            "闭关.最多单位数",
        )
        duration = _require_positive_int(self._rules.get("持续秒数"), "闭关.持续秒数")
        if seconds * maximum != duration:
            raise JsonDataError("闭关持续秒数必须等于托管单位秒数乘最多单位数")
        self._active_seconds = _require_active_seconds(self._rules, duration)
        self._maximum_participants = _require_positive_int(
            self._rules.get("参与用户上限"), "闭关.参与用户上限"
        )
        self._state_id = _require_text(self._rules.get("行为状态"), "闭关.行为状态")
        if self._player_state.state_type(self._state_id) != "行为":
            raise JsonDataError("闭关.行为状态必须引用行为状态")
        if self._rules.get("允许提前出关") is not True:
            raise JsonDataError("当前闭关实现要求允许提前出关")
        if (
            self._rules.get("提前出关单位数", self._rules.get("提前出关轮数"))
            != "向下取整"
        ):
            raise JsonDataError("闭关提前出关单位数必须向下取整")
        growth = _require_mapping(self._rules.get("每轮经验"), "闭关.每轮经验")
        if growth.get("等级取值") != "开始时":
            raise JsonDataError("闭关每轮经验必须使用开始时等级")
        self._experience_base = _nonnegative_int(
            growth.get("基础"), "闭关.每轮经验.基础"
        )
        self._experience_per_level = _nonnegative_int(
            growth.get("每级"), "闭关.每轮经验.每级"
        )
        settlement = _require_mapping(self._rules.get("成长结算"), "闭关.成长结算")
        if settlement != {
            "人物经验": True,
            "武器经验": False,
            "正式参与者分别结算": True,
        }:
            raise JsonDataError("闭关成长结算必须分别增加人物经验且不增加武器经验")
        recovery = _require_mapping(self._rules.get("每轮恢复"), "闭关.每轮恢复")
        if recovery.get("最多恢复至上限") is not True:
            raise JsonDataError("闭关恢复必须限制在资源上限")
            # 同行道侣按「并肩」算正式角色，且允许没有道侣（「可无」）。声明在数据里、
            # 判定在结算处；这里读死，免得数据说一套、实现做另一套。
            # 注意数据装载后已被冻结（数组是元组、对象是只读映射），要按结构比而不是按字面比。
        companion_rule = self._rules.get("同行道侣")
        if not (
            isinstance(companion_rule, Sequence)
            and len(companion_rule) == 1
            and isinstance(companion_rule[0], Mapping)
            and dict(companion_rule[0]) == {"方式": "并肩", "要求": "可无"}
        ):
            raise JsonDataError("闭关同行道侣必须是并肩且可无")
        self._health_ratio = _ratio(
            recovery.get("血气上限比例"), "闭关.每轮恢复.血气上限比例"
        )
        self._spirit_ratio = _ratio(
            recovery.get("精神上限比例"), "闭关.每轮恢复.精神上限比例"
        )
        self._soul_ratio = _ratio(
            recovery.get("神魂上限比例"), "闭关.每轮恢复.神魂上限比例"
        )
        self._insight_probabilities: dict[str, float] = {}
        for category, gain_name in (("功法", "功法取得"), ("真意", "真意取得")):
            insight = _require_mapping(
                self._rules.get(f"{category }感悟"), f"闭关.{category }感悟"
            )
            expected = {
                "判定对象": "玩家",
                "每轮独立判定": True,
                "候选来源": "玩家虚拟全池",
                "抽取模式": ALLOW_REPEATS,
                "品级来源": "随机奖励",
                "取得规则": f"修行所得.{gain_name }",
            }
            if any(insight.get(key) != value for key, value in expected.items()):
                raise JsonDataError(f"闭关{category }感悟规则与当前玩家全池契约不一致")
            self._insight_probabilities[category] = _ratio(
                insight.get("概率"), f"闭关.{category }感悟.概率"
            )
        self._initialized = True
        return self.status()

    @property
    def behavior_state_id(self) -> str:
        """当前玩法规则装载的行为状态编号。"""
        return self._state_id

    def status(self) -> RetreatStatus:
        technique = self._insight_probabilities.get("功法", 0.0)
        intent = self._insight_probabilities.get("真意", 0.0)
        return RetreatStatus(
            self._initialized,
            int(self._rules.get("托管单位秒数", self._rules.get("每轮秒数", 0))),
            int(self._rules.get("最多单位数", self._rules.get("最多轮数", 0))),
            int(self._rules.get("持续秒数", 0)),
            float(technique),
            float(intent),
            active_seconds=int(self._active_seconds),
        )

    @replay_after_race("command")
    async def start(
        self, command: RetreatStartCommand, *, guard_operations: tuple[DatabaseMutation, ...] = (),
    ) -> RetreatStarted:
        self._require_initialized()
        owner = _user_id(command.owner_user_id)
        request_id = _require_text(command.request_id, "request_id")
        participants = _participants(
            owner, command.participant_user_ids, self._maximum_participants
        )
        if command.seed is not None and (
            isinstance(command.seed, bool) or not isinstance(command.seed, int)
        ):
            raise TypeError("闭关种子必须是整数")
        if command.started_at is not None:
            utc(command.started_at, label="闭关时间", naive="reject")
        active_seconds = self.status().active_seconds
        if command.active_seconds is not None and (
            command.active_seconds != active_seconds
        ):
            raise RetreatConflictError("闭关主动秒数与当前规则不一致")
        replay = await self._start_replay(
            owner,
            request_id,
            participants,
            command.seed,
            command.started_at,
            active_seconds=command.active_seconds,
        )
        if replay is not None:
            return replay
        seed = (
            command.seed
            if command.seed is not None
            else _stable_seed(owner, request_id)
        )
        started_at = utc(command.started_at, label="闭关时间", naive="reject")
        maximum_ends_at = started_at + timedelta(seconds=self.status().maximum_seconds)
        session_id = hashlib.sha256(
            f"{owner }\0{request_id }".encode()
        ).hexdigest()[:24]

        locations = [
            await self._location.current(game_user_id) for game_user_id in participants
        ]
        if any(
            not self._location.same_place(locations[0], value)
            for value in locations[1:]
        ):
            raise RetreatConflictError("参与用户必须位于同一空间和坐标")
        if locations[0].space_type != "地表":
            raise RetreatConflictError("芥子空间内不能闭关")
        location = self._world.locate(LocationQuery(xy=locations[0].xy))
        if not location.location_key or "闭关" not in location.available_functions:
            raise RetreatConflictError("当前位置不能闭关")

        transitions = []
        user_results: dict[str, dict[str, object]] = {}
        source = random.Random(seed)
        astral_state = self._astral.current(started_at)
        experience_rate = float(astral_state.phase.effects.get("修炼效率", 1.0))
        draft = _RetreatDraft(
            command, owner, participants, session_id, source, transitions, user_results,
            experience_rate,
        )
        formal_count = await self._plan_retreat_participants(draft)
        companion_count = sum(1 for result in user_results.values() if "道侣" in result)

        session_value = {
            "航道": {
                "编号": astral_state.phase.phase_id,
                "名称": astral_state.phase.name,
                "修炼效率": experience_rate,
            },
            "开始请求": request_id,
            "发起者": owner,
            "参与用户": list(participants),
            "地点": location.location_name,
            "坐标": list(location.xy),
            "正式角色数": formal_count,
            "同行道侣数": companion_count,
            "每轮秒数": self.status().unit_seconds,
            "最多轮数": self.status().maximum_units,
            "主动秒数": active_seconds,
            "开始时间": started_at.isoformat(),
            "最晚出关时间": maximum_ends_at.isoformat(),
            "种子": seed,
            "用户结果": user_results,
        }
        operations: list[DatabaseMutation] = [
            *(LocationMutation(value.game_user_id, value.xy, value.version,
                               value.space_type, value.space_id, check_only=True)
              for value in locations),
            StateMutation(owner, SESSION_STATE, session_id, session_value, 0),
            *(plan.mutation for plan in transitions),
            *draft.treasure_guards,
        ]
        for game_user_id in participants:
            previous = await self._database.get(
                StateAddress(game_user_id, LATEST_STATE, LATEST_KEY)
            )
            operations.append(
                StateMutation(
                    game_user_id,
                    LATEST_STATE,
                    LATEST_KEY,
                    {"发起者": owner, "闭关编号": session_id},
                    previous.version if previous else 0,
                )
            )
        try:
            if any(not row.check_only for row in guard_operations):
                raise ValueError("活动上下文只接受只读守卫")
            operations.extend(row for row in guard_operations if not isinstance(row, StateMutation))
            operations = self._player_state.merge_guard(
                tuple(row for row in guard_operations if isinstance(row, StateMutation)), operations,
            )
            operations = self._player_state.merge_guard(draft.admission_guards, operations)
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id=owner,
                    request_id=request_id,
                    business_type="闭关开始",
                    operations=tuple(operations),
                    payload={"闭关编号": session_id, "参与用户": list(participants)},
                )
            )
        except (StateConflictError, IdempotencyConflictError, PlayerStateConflictError) as exc:
            raise RetreatConflictError(str(exc)) from exc
        return RetreatStarted(
            session_id,
            location.location_name,
            len(participants),
            formal_count,
            started_at,
            maximum_ends_at,
            receipt.replayed,
            companion_count=companion_count,
            character_count=formal_count,
            active_seconds=active_seconds,
        )

    async def _plan_retreat_participants(self, draft: _RetreatDraft) -> int:
        """逐位参与者算闭关结果，返回正式角色数；只写进 user_results，不改别处。"""

        formal_count = 0

        for game_user_id in draft.participants:
            try:
                draft.admission_guards.extend(await self._player_state.plan_guard(
                    game_user_id, "空闲或托管",
                ))
            except PlayerStateConflictError as exc:
                raise RetreatConflictError(f"{game_user_id}无法开始闭关:{exc}") from exc
            draft.transitions.append(
                await self._player_state.plan_transition(
                    StateTransitionCommand(
                        game_user_id=game_user_id,
                        request_id=draft.command.request_id,
                        state_type="行为",
                        target_state_id=self._state_id,
                        context={
                            "闭关编号": draft.session_id,
                            "发起者": draft.owner,
                            "参与人数": len(draft.participants),
                        },
                    )
                )
            )
            profile = await self._character.profile(game_user_id, include_collections=False)
            formal_count += 1
            activation = None
            insight_attempts = 1
            round_experience = self._round_experience(profile.level)
            treatment_multiplier = 1
            active_treasure, treasure_guard = await self._innate_treasure.plan_active(game_user_id)
            draft.treasure_guards.append(treasure_guard)
            if active_treasure is not None:
                effect = active_treasure.effect
                if effect.node in {"闭关开始", "闭关疗伤"}:
                    effects: dict[str, int] = {}
                    if effect.ability == "增加每轮感悟判定":
                        added = int(effect.values["次数"])
                        insight_attempts += added
                        effects = {"额外感悟次数": added}
                    elif effect.ability == "提高每轮经验":
                        ratio = float(effect.values["比例"])
                        before = round_experience
                        round_experience = max(
                            before + 1, math.ceil(before * (1 + ratio))
                        )
                        effects = {"原每轮经验": before, "现每轮经验": round_experience}
                    elif effect.ability == "增加每轮疗养进度":
                        treatment_multiplier += int(effect.values["进度"])
                        effects = {"疗养进度倍率": treatment_multiplier}
                    if effects:
                        activation = {
                            "编号": active_treasure.treasure_id,
                            "名称": active_treasure.name,
                            "权柄": active_treasure.authority,
                            **effects,
                        }
            result: dict[str, object] = {
                "人物": {
                    "名称": profile.name,
                    "开始等级": profile.level,
                    "每轮经验": _apply_rate(round_experience, draft.experience_rate),
                    "修炼效率": draft.experience_rate,
                    "疗养进度倍率": treatment_multiplier,
                },
                "功法感悟": self._precompute_insights(
                    draft.source,
                    insight_attempts,
                    "功法",
                    self._insight_probabilities["功法"],
                ),
                "真意感悟": self._precompute_insights(
                    draft.source,
                    insight_attempts,
                    "真意",
                    self._insight_probabilities["真意"],
                ),
                "先天灵宝": activation,
            }
            active = await self._companion.active(game_user_id)
            if active is not None:
                instance = await self._companion.instance(
                    game_user_id, active.companion_id
                )
                if instance is None:
                    raise RetreatStateError("同行道侣缺少实例")
                definition = self._companion.definition(active.companion_id)
                result["道侣"] = {
                    "编号": active.companion_id,
                    "名称": definition.name,
                    "开始等级": instance.level,
                    "每轮经验": _apply_rate(
                        self._round_experience(instance.level), draft.experience_rate
                    ),
                }
                formal_count += 1
            draft.user_results[game_user_id] = result

        return formal_count

    async def progress(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> RetreatProgress:
        normalized_user_id = _user_id(game_user_id)
        ref = await self._session_for(normalized_user_id)
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        settlement = await self._database.get(
            StateAddress(owner, SETTLEMENT_STATE, session_id)
        )
        current = utc(now, label="闭关时间", naive="reject")
        started = parse_time(session.get("开始时间"), "闭关.开始时间", _require_text, RetreatStateError)
        maximum_ends = parse_time(session.get("最晚出关时间"), "闭关.最晚出关时间", _require_text, RetreatStateError)
        if settlement is None:
            completed = self._completed_units(started, current)
            settled = False
            remaining = max(0, math.ceil((maximum_ends - current).total_seconds()))
        else:
            completed = _nonnegative_int(
                settlement.value.get("完成轮数"), "闭关结算.完成轮数"
            )
            settled = True
            remaining = 0
        results = _require_mapping(session.get("用户结果"), "闭关.用户结果")
        own = _require_mapping(results.get(normalized_user_id), "闭关.本人结果")
        own_insights = _insights(own.get("功法感悟"), completed, "功法") + _insights(
            own.get("真意感悟"), completed, "真意"
        )
        group_insights = sum(
            len(
                _insights(
                    _require_mapping(value, "闭关.用户结果[]").get("功法感悟"),
                    completed,
                    "功法",
                )
            )
            + len(
                _insights(
                    _require_mapping(value, "闭关.用户结果[]").get("真意感悟"),
                    completed,
                    "真意",
                )
            )
            for value in results.values()
        )
        return RetreatProgress(
            session_id,
            _require_text(session.get("地点"), "闭关.地点"),
            len(_require_texts(session.get("参与用户"), "闭关.参与用户")),
            remaining,
            current >= maximum_ends,
            settled,
            normalized_user_id == owner and not settled,
            group_insights,
            own_insights,
            _nonnegative_int(session.get("同行道侣数"), "闭关.同行道侣数"),
        )

    async def lifecycle(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> ActivityLifecycle:
        """从持久化会话恢复统一生命周期视图。"""

        normalized = _user_id(game_user_id)
        ref = await self._session_for(normalized, require_active=False)
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        settlement = await self._database.get(
            StateAddress(owner, SETTLEMENT_STATE, session_id)
        )
        return self._activity.view(
            ActivityFacts(
                activity_type="闭关",
                activity_id=session_id,
                owner_id=owner,
                participant_user_ids=_require_texts(
                    session.get("参与用户"), "闭关.参与用户"
                ),
                settlement_user_ids=(owner,),
                phase="settled" if settlement is not None else "running",
                started_at=parse_time(session.get("开始时间"), "闭关.开始时间", _require_text, RetreatStateError),
                ends_at=parse_time(session.get("最晚出关时间"), "闭关.最晚出关时间", _require_text, RetreatStateError),
                completed_at=(
                    parse_time(settlement.value.get("出关时间"), "闭关.出关时间", _require_text, RetreatStateError)
                    if settlement is not None
                    else None
                ),
                early_settlement=True,
            ),
            normalized,
            now=utc(now, label="闭关时间", naive="reject"),
        )

    @replay_after_race()
    async def settle(
        self,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
        expected_session_id: str | None = None,
    ) -> RetreatSettlement:
        normalized_user_id = _user_id(game_user_id)
        request_id = _require_text(request_id, "request_id")
        committed = await self._database.committed_transaction(normalized_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != "闭关出关":
                raise RetreatConflictError("请求编号已经用于其他操作")
            original_session = _require_text(committed.payload.get("闭关编号"), "闭关回执.闭关编号")
            if expected_session_id is not None and original_session != expected_session_id:
                raise RetreatConflictError("请求编号已经用于其他闭关会话")
            record = await self._database.get(StateAddress(normalized_user_id, SETTLEMENT_STATE, original_session))
            if record is None:
                raise RetreatStateError("原闭关结算记录不存在")
            return self._settlement(original_session, record.value, replayed=True)
        ref = await self._session_for(normalized_user_id, require_active=False)
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        if expected_session_id is not None and session_id != expected_session_id:
            raise RetreatConflictError("当前闭关会话已经变化")
        if normalized_user_id != owner:
            raise RetreatLeaderRequiredError("本次闭关由领队统一带领出关")
        existing = await self._database.get(
            StateAddress(owner, SETTLEMENT_STATE, session_id)
        )
        if existing is not None:
            raise RetreatInactiveError("本次闭关已经结算,当前没有进行中的闭关")
        await self._require_active(normalized_user_id, session_id)
        settled_at = utc(now, label="闭关时间", naive="reject")
        started_at = parse_time(session.get("开始时间"), "闭关.开始时间", _require_text, RetreatStateError)
        completed = self._completed_units(started_at, settled_at)
        draft = _SettlementDraft(
            participants=_require_texts(session.get("参与用户"), "闭关.参与用户"),
            raw_results=_require_mapping(session.get("用户结果"), "闭关.用户结果"),
            completed=completed,
            recovery_rounds=min(1.0, completed * self._health_ratio),
            spirit_rounds=min(1.0, completed * self._spirit_ratio),
            soul_rounds=min(1.0, completed * self._soul_ratio),
        )
        await self._plan_retreat_settlements(draft, session_id)
        settlement_value = {
            "地点": session["地点"],
            "完成轮数": completed,
            "最多轮数": self.status().maximum_units,
            "参与用户": list(draft.participants),
            "用户结果": draft.summaries,
            "出关时间": settled_at.isoformat(),
        }
        plan = SettlementTransactionPlan(
            result_operations=tuple(draft.result_operations),
            reward_operations=tuple(draft.reward_operations),
            release_operations=tuple(draft.release_operations),
            record_operations=(
                StateMutation(owner, SETTLEMENT_STATE, session_id, settlement_value, 0),
            ),
        )
        try:
            receipt = await self._database.commit(
                plan.command(
                    game_user_id=owner,
                    request_id=request_id,
                    business_type="闭关出关",
                    payload={"闭关编号": session_id, "完成轮数": completed},
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            raise RetreatConflictError(str(exc)) from exc
        return self._settlement(session_id, settlement_value, replayed=receipt.replayed)

    async def _plan_retreat_settlements(
        self, draft: _SettlementDraft, session_id: str
    ) -> None:
        """逐位参与者算闭关结算，写进四张表；不动别处。"""
        for participant in draft.participants:
            state_snapshot = await self._player_state.current(participant)
            behavior = state_snapshot.states["行为"] if state_snapshot else None
            if (behavior is None or behavior.state_id != self._state_id
                    or str(behavior.context.get("闭关编号") or "") != session_id):
                raise RetreatConflictError("参与者闭关会话已经变化")
            raw = _require_mapping(
                draft.raw_results.get(participant), f"闭关.用户结果.{participant }"
            )
            player = _require_mapping(raw.get("人物"), "闭关.人物")
            await self._character.profile(participant, include_collections=False)
            player_experience = (
                _nonnegative_int(player.get("每轮经验"), "人物.每轮经验")
                * draft.completed
            )
            player_plan = await self._character.plan_retreat_settlement(
                participant,
                experience=player_experience,
                health_recovery_ratio=draft.recovery_rounds,
                spirit_recovery_ratio=draft.spirit_rounds,
                soul_recovery_ratio=draft.soul_rounds,
            )
            draft.result_operations.append(player_plan.operation)
            player_treatment = await self._injury.plan_treatment(
                participant,
                PLAYER_KEY,
                draft.completed
                * _require_positive_int(
                    player.get("疗养进度倍率"), "人物.疗养进度倍率"
                ),
            )
            if player_treatment.mutation is not None:
                draft.result_operations.append(player_treatment.mutation)
            characters = [
                {
                    "名称": _require_text(player.get("名称"), "闭关.人物.名称"),
                    "道侣": False,
                    "经验": player_plan.experience_gained,
                    "原等级": player_plan.level_before,
                    "现等级": player_plan.level_after,
                    "血气": player_plan.resources.health,
                    "精神": player_plan.resources.spirit,
                    "神魂": player_plan.resources.soul,
                    "血气上限": player_plan.resources.health_max,
                    "精神上限": player_plan.resources.spirit_max,
                    "神魂上限": player_plan.resources.soul_max,
                    "疗伤": _injury_changes(player_treatment.changes),
                    "剩余伤势": [
                        dict(value)
                        for value in self._injury.summary(
                            player_treatment.state
                        ).entries
                    ],
                }
            ]
            companion = raw.get("道侣")
            await self._plan_companion_settlement(
                draft, characters, companion, participant
            )
            unlocked = _insights(
                raw.get("功法感悟"), draft.completed, "功法"
            ) + _insights(raw.get("真意感悟"), draft.completed, "真意")
            acquisition_plan = await self._asset.plan_cultivation_acquisitions(
                participant,
                tuple(
                    CultivationAcquisition(
                        value.category, value.content_id, value.grade_id
                    )
                    for value in unlocked
                ),
            )
            draft.reward_operations.extend(acquisition_plan.operations)
            insights = [
                {
                    "轮次": source.round_number,
                    "编号": result.content_id,
                    "品级": result.grade.grade_id,
                    "结果": result.outcome,
                    "类别": result.category,
                }
                for source, result in zip(
                    unlocked, acquisition_plan.results, strict=True
                )
            ]
            draft.release_operations.append(
                (await self._player_state.plan_finish_behavior(participant, snapshot=state_snapshot)).mutation
            )
            draft.summaries.append(
                {
                    "用户": participant,
                    "人物": _require_text(player.get("名称"), "闭关.人物.名称"),
                    "角色": characters,
                    "功法感悟": [
                        value for value in insights if value["类别"] == "功法"
                    ],
                    "真意感悟": [
                        value for value in insights if value["类别"] == "真意"
                    ],
                    "先天灵宝": raw.get("先天灵宝"),
                }
            )

    async def _plan_companion_settlement(
        self,
        draft: _SettlementDraft,
        characters: list[dict[str, object]],
        companion: object,
        participant: str,
    ) -> None:
        """道侣那一段：有它就一并结算与疗伤，登记进操作表与角色条目。"""
        if companion is not None:
            companion_value = _require_mapping(companion, "闭关.道侣")
            companion_experience = (
                _nonnegative_int(companion_value.get("每轮经验"), "道侣.每轮经验")
                * draft.completed
            )
            companion_plan = await self._companion.plan_retreat_settlement(
                participant,
                companion_id=_require_text(
                    companion_value.get("编号"), "闭关.道侣.编号"
                ),
                experience=companion_experience,
                health_recovery_ratio=draft.recovery_rounds,
                spirit_recovery_ratio=draft.spirit_rounds,
                soul_recovery_ratio=draft.soul_rounds,
            )
            draft.result_operations.append(companion_plan.operation)
            companion_treatment = await self._injury.plan_treatment(
                participant,
                companion_subject(companion_plan.companion_id),
                draft.completed,
            )
            if companion_treatment.mutation is not None:
                draft.result_operations.append(companion_treatment.mutation)
            characters.append(
                {
                    "名称": _require_text(
                        companion_value.get("名称"), "闭关.道侣.名称"
                    ),
                    "道侣": True,
                    "经验": companion_plan.experience_gained,
                    "原等级": companion_plan.level_before,
                    "现等级": companion_plan.level_after,
                    "血气": companion_plan.resources.health,
                    "精神": companion_plan.resources.spirit,
                    "神魂": companion_plan.resources.soul,
                    "血气上限": companion_plan.resources.health_max,
                    "精神上限": companion_plan.resources.spirit_max,
                    "神魂上限": companion_plan.resources.soul_max,
                    "疗伤": _injury_changes(companion_treatment.changes),
                    "剩余伤势": [
                        dict(value)
                        for value in self._injury.summary(
                            companion_treatment.state
                        ).entries
                    ],
                }
            )

    def _precompute_insights(
        self,
        source: random.Random,
        attempts_per_round: int = 1,
        category: str = "功法",
        probability: float | None = None,
    ) -> list[dict[str, object]]:
        threshold = (
            self._insight_probabilities[category]
            if probability is None
            else probability
        )
        result: list[dict[str, object]] = []
        for round_number in range(1, self.status().maximum_units + 1):
            for _ in range(attempts_per_round):
                if source.random() >= threshold:
                    continue
                content = self._pool.draw(
                    PoolRequest(
                        section=category,
                        count=1,
                        mode=ALLOW_REPEATS,
                        full_pool=True,
                        seed=source.getrandbits(64),
                    )
                ).entity_ids[0]
                grade = self._asset.draw_drop_grade(seed=source.getrandbits(64))
                result.append(
                    {"轮次": round_number, "编号": content, "品级": grade.grade_id}
                )
        return result

    def _round_experience(self, level: int) -> int:
        return self._experience_base + level * self._experience_per_level

    def _completed_units(self, started_at: datetime, current: datetime) -> int:
        elapsed = max(0, int((current - started_at).total_seconds()))
        return min(
            self.status().maximum_units, elapsed // self.status().unit_seconds
        )

    async def committed_start(self, game_user_id: str, request_id: str) -> RetreatStarted | None:
        """玩法重新寻路、解析当前同行之前，先只读回放原开始事实。"""
        self._require_initialized()
        return await self._start_replay(_user_id(game_user_id), _require_text(request_id, "request_id"))

    async def _start_replay(
        self, owner: str, request_id: str, requested_participants: tuple[str, ...] | None = None,
        seed: int | None = None, started_at: datetime | None = None,
        active_seconds: int | None = None,
    ) -> RetreatStarted | None:
        committed = await self._database.committed_transaction(owner, request_id)
        if committed is not None and committed.receipt.business_type != "闭关开始":
            raise RetreatConflictError("请求编号已经用于其他操作")
        if committed is None:
            return None
        session_id = _require_text(committed.payload.get("闭关编号"), "闭关回执.闭关编号")
        session = await self._database.get(StateAddress(owner, SESSION_STATE, session_id))
        if session is None:
            raise RetreatStateError("原闭关会话不存在")
        raw = session.value
        if raw.get("开始请求") != request_id or raw.get("发起者") != owner:
            raise RetreatConflictError("请求编号与原闭关会话不一致")
        participants = _require_texts(raw.get("参与用户"), "闭关.参与用户")
        stored_active = _nonnegative_int(
            raw.get("主动秒数", self._active_seconds), "闭关.主动秒数"
        )
        if ((requested_participants is not None and requested_participants != participants)
                or (seed is not None and seed != raw.get("种子"))
                or (started_at is not None
                    and utc(started_at, label="闭关时间", naive="reject")
                    != parse_time(raw.get("开始时间"), "闭关.开始时间",
                                  _require_text, RetreatStateError))
                or (active_seconds is not None and active_seconds != stored_active)):
            raise RetreatConflictError("请求编号已经用于其他闭关参数")
        roles = _require_positive_int(raw.get("正式角色数"), "闭关.正式角色数")
        return RetreatStarted(
            session_id,
            _require_text(raw.get("地点"), "闭关.地点"),
            len(participants),
            roles,
            parse_time(raw.get("开始时间"), "闭关.开始时间", _require_text, RetreatStateError),
            parse_time(raw.get("最晚出关时间"), "闭关.最晚出关时间", _require_text, RetreatStateError),
            True,
            companion_count=_nonnegative_int(raw.get("同行道侣数"), "闭关.同行道侣数"),
            character_count=roles,
            active_seconds=stored_active,
        )

    async def _session_for(
        self, game_user_id: str, *, require_active: bool = True
    ) -> RetreatSession:
        latest = await self._database.get(
            StateAddress(_user_id(game_user_id), LATEST_STATE, LATEST_KEY)
        )
        if latest is None:
            if await self._retreat_behavior(game_user_id) is not None:
                raise RetreatStateError("闭关中缺少最近闭关记录")
            raise RetreatInactiveError("当前没有可查看的闭关")
        value = _require_mapping(latest.value, "最近闭关")
        owner = _require_text(value.get("发起者"), "最近闭关.发起者")
        session_id = _require_text(value.get("闭关编号"), "最近闭关.闭关编号")
        session = await self._database.get(
            StateAddress(owner, SESSION_STATE, session_id)
        )
        if session is None:
            raise RetreatStateError("闭关会话不存在")
        if require_active:
            await self._require_active(game_user_id, session_id)
        return RetreatSession(owner, session_id, session.value)

    async def _retreat_behavior(self, game_user_id: str) -> StateSlot | None:
        state = await self._player_state.current(_user_id(game_user_id))
        behavior = state.states.get("行为") if state is not None else None
        return behavior if behavior is not None and behavior.state_id == self._state_id else None

    async def _require_active(self, game_user_id: str, session_id: str) -> None:
        behavior = await self._retreat_behavior(game_user_id)
        if behavior is None:
            raise RetreatInactiveError("当前没有进行中的闭关")
        if str(behavior.context.get("闭关编号") or "").strip() != session_id:
            raise RetreatStateError("当前行为与最近闭关不一致")

    def _settlement(
        self,
        session_id: str,
        value: Mapping[str, object],
        *,
        replayed: bool,
    ) -> RetreatSettlement:
        users = tuple(
            _user_summary(self._data, _require_mapping(raw, "闭关结算.用户结果[]"))
            for raw in _require_sequence(value.get("用户结果"), "闭关结算.用户结果")
        )
        return RetreatSettlement(
            session_id,
            _require_text(value.get("地点"), "闭关结算.地点"),
            len(_require_texts(value.get("参与用户"), "闭关结算.参与用户")),
            users,
            parse_time(value.get("出关时间"), "闭关结算.出关时间", _require_text, RetreatStateError),
            replayed,
        )

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("闭关核心尚未初始化")


def _user_summary(data: JsonDataService, value: Mapping[str, object]) -> RetreatUserSummary:
    characters = tuple(
        RetreatCharacterSummary(
            _require_text(row.get("名称"), "闭关结算.角色.名称"),
            _boolean(row.get("道侣"), "闭关结算.角色.道侣"),
            _nonnegative_int(row.get("经验"), "闭关结算.角色.经验"),
            _require_positive_int(row.get("原等级"), "闭关结算.角色.原等级"),
            _require_positive_int(row.get("现等级"), "闭关结算.角色.现等级"),
            UnitResources(
                health=float(_require_number(row.get("血气"), "闭关结算.角色.血气")),
                spirit=float(_require_number(row.get("精神"), "闭关结算.角色.精神")),
                soul=float(_require_number(row.get("神魂"), "闭关结算.角色.神魂")),
                health_max=float(
                    _require_number(row.get("血气上限"), "闭关结算.角色.血气上限")
                ),
                spirit_max=float(
                    _require_number(row.get("精神上限"), "闭关结算.角色.精神上限")
                ),
                soul_max=float(
                    _require_number(row.get("神魂上限"), "闭关结算.角色.神魂上限")
                ),
            ),
            tuple(
                InjuryStackChange(
                    _require_text(change.get("编号"), "闭关结算.角色.疗伤.编号"),
                    _require_text(change.get("名称"), "闭关结算.角色.疗伤.名称"),
                    _require_positive_int(
                        change.get("原层数"), "闭关结算.角色.疗伤.原层数"
                    ),
                    _nonnegative_int(change.get("现层数"), "闭关结算.角色.疗伤.现层数"),
                )
                for change in (
                    _require_mapping(item, "闭关结算.角色.疗伤[]")
                    for item in _require_sequence(
                        row.get("疗伤", ()), "闭关结算.角色.疗伤", allow_empty=True
                    )
                )
            ),
            tuple(
                InjuryStack(
                    _require_text(injury.get("编号"), "闭关结算.角色.剩余伤势.编号"),
                    _require_text(injury.get("名称"), "闭关结算.角色.剩余伤势.名称"),
                    _require_positive_int(
                        injury.get("层数"), "闭关结算.角色.剩余伤势.层数"
                    ),
                )
                for injury in (
                    _require_mapping(item, "闭关结算.角色.剩余伤势[]")
                    for item in _require_sequence(
                        row.get("剩余伤势", ()),
                        "闭关结算.角色.剩余伤势",
                        allow_empty=True,
                    )
                )
            ),
        )
        for row in (
            _require_mapping(raw, "闭关结算.角色[]")
            for raw in _require_sequence(value.get("角色"), "闭关结算.角色")
        )
    )
    insights = tuple(
        RetreatInsight(
            _require_positive_int(row.get("轮次"), f"闭关结算.{category }感悟.轮次"),
            _require_text(row.get("编号"), f"闭关结算.{category }感悟.编号"),
            _require_text(row.get("品级"), f"闭关结算.{category }感悟.品级"),
            _insight_outcome(row.get("结果")),
            category,
        )
        for category in data.build_card_sections()
        for row in (
            _require_mapping(raw, f"闭关结算.{category }感悟[]")
            for raw in _require_sequence(
                value.get(f"{category }感悟"),
                f"闭关结算.{category }感悟",
                allow_empty=True,
            )
        )
    )
    return RetreatUserSummary(
        _require_text(value.get("用户"), "闭关结算.用户"),
        _require_text(value.get("人物"), "闭关结算.人物"),
        characters,
        insights,
        _payload_activation(value.get("先天灵宝")),
    )


def _insights(
    value: object, completed_units: int, category: str = "功法"
) -> tuple[RetreatInsight, ...]:
    label = f"{category }感悟"
    return tuple(
        RetreatInsight(
            _require_positive_int(row.get("轮次"), f"{label }.轮次"),
            _require_text(row.get("编号"), f"{label }.编号"),
            _require_text(row.get("品级"), f"{label }.品级"),
            category=category,
        )
        for row in (
            _require_mapping(raw, f"{label }[]")
            for raw in _require_sequence(value, label, allow_empty=True)
        )
        if _require_positive_int(row.get("轮次"), f"{label }.轮次") <= completed_units
    )


def _injury_changes(values: tuple[InjuryChange, ...]) -> list[dict[str, object]]:
    return [
        {
            "编号": value.injury_id,
            "名称": value.name,
            "原层数": value.before_stacks,
            "现层数": value.after_stacks,
        }
        for value in values
    ]


def _payload_activation(value: object) -> RetreatTreasure | None:
    if value is None:
        return None
    raw = _require_mapping(value, "闭关结算.先天灵宝")
    identity = (
        _require_text(raw.get("编号"), "闭关结算.先天灵宝.编号"),
        _require_text(raw.get("名称"), "闭关结算.先天灵宝.名称"),
    )
    _require_text(raw.get("权柄"), "闭关结算.先天灵宝.权柄")
    if "额外感悟次数" in raw:
        return RetreatTreasure(*identity, extra_insights=_require_positive_int(
            raw["额外感悟次数"], "闭关结算.先天灵宝.额外感悟次数",
        ))
    if "原每轮经验" in raw or "现每轮经验" in raw:
        return RetreatTreasure(
            *identity,
            experience_before=_nonnegative_int(raw.get("原每轮经验"), "闭关结算.先天灵宝.原每轮经验"),
            experience_after=_require_positive_int(raw.get("现每轮经验"), "闭关结算.先天灵宝.现每轮经验"),
        )
    if "疗养进度倍率" in raw:
        return RetreatTreasure(*identity, treatment_multiplier=_require_positive_int(
            raw["疗养进度倍率"], "闭关结算.先天灵宝.疗养进度倍率",
        ))
    return RetreatTreasure(*identity, historical_summary=_require_text(
        raw.get("结果"), "闭关结算.先天灵宝.结果",
    ))


def _apply_rate(value: int, rate: float) -> int:
    return int(value * rate)


def _insight_outcome(value: object) -> str:
    outcome = _require_text(value, "闭关结算.感悟.结果")
    if outcome not in {"新得", "复悟"}:
        raise RetreatStateError(f"未知感悟结果:{outcome }")
    return outcome


def _participants(owner: str, values: tuple[str, ...], maximum: int) -> tuple[str, ...]:
    return participants(owner, values, maximum, "闭关", _user_id)


def _stable_seed(owner: str, request_id: str) -> int:
    return int.from_bytes(
        hashlib.sha256(f"{owner }\0{request_id }".encode()).digest()[:8]
    )


def _require_active_seconds(rules: Mapping[str, object], duration: int) -> int:
    """读「主动秒数」并校验它不超过总时长；主动倒计时与总时长是两件事。"""

    active = positive_int(
        rules.get("主动单位秒数", rules.get("主动秒数")),
        "闭关.主动单位秒数",
        error=JsonDataError,
    )
    if active > duration:
        raise JsonDataError("闭关主动单位秒数不能超过持续秒数")
    return active


def _require_mapping(value: object, label: str) -> Mapping[str, object]:
    return require_mapping(value, label, error=RetreatStateError)


def _require_sequence(
    value: object, label: str, *, allow_empty: bool = False
) -> Sequence[object]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise RetreatStateError(f"{label }必须是数组")
    if not allow_empty and not value:
        raise RetreatStateError(f"{label }不能为空")
    return value


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    return tuple(
        _require_text(raw, f"{label }[]") for raw in _require_sequence(value, label)
    )


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=RetreatStateError)


def _user_id(value: object) -> str:
    """取有效的 user_id：非空文本（去空白），否则抛 ValueError。逻辑在 data/fields.py 一份。"""
    return nonempty_text(value, "game_user_id", error=ValueError)


def _require_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=RetreatStateError)


def _nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=RetreatStateError)


def _require_number(value: object, label: str) -> int | float:
    return number(value, label, error=RetreatStateError, preserve=True)


def _ratio(value: object, label: str) -> float:
    number = _require_number(value, label)
    if not 0 <= number <= 1:
        raise JsonDataError(f"{label }必须在0至1之间")
    return float(number)


def _boolean(value: object, label: str) -> bool:
    return boolean(value, label, error=RetreatStateError)


__all__ = ["RetreatService"]
