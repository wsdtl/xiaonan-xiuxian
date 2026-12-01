"""预计算、按完整活动单位解封并原子结算多人采集。

双份设定：本注释 + 文档/设计/基础玩法规则.md。
仍有血气的同行道侣以“相助”方式增加一个单位，所得归所属玩家纳戒。
"""

from __future__ import annotations

from plugins.xiuxian.game.core.database import replay_after_race

from random import Random

import hashlib
import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from plugins.xiuxian.game.core.activity_shared import (
    ActivityRetention,
    parse_time,
    participants,
    utc,
)
from plugins.xiuxian.game.core.asset import AssetService, InventoryAdjustment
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
    SharedEntityMutation,
    SharedMemberMutation,
    IdempotencyConflictError,
    StateAddress,
    StateConflictError,
    StateMutation,
    TransactionCommand,
)
from plugins.xiuxian.game.core.innate_treasure import (
    InnateTreasureActivation,
    InnateTreasureService,
)
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.player_state import (
    PlayerStateConflictError, PlayerStateService, StateSlot, StateTransitionCommand,
)
from plugins.xiuxian.game.core.pool import ALLOW_REPEATS, PoolRequest, PoolService
from plugins.xiuxian.game.core.sect import SectService
from plugins.xiuxian.game.core.sect_progress import SectProgressService
from plugins.xiuxian.game.core.world import LocationQuery, LocationView, WorldService

from .plan import plan_drop_hits
from .contracts import (
    GatheringSession,
    MINIMUM_TREASURE_BONUS,
    GatheredItem,
    GatheringConflictError,
    GatheringInactiveError,
    GatheringLeaderRequiredError,
    GatheringModeStatus,
    GatheringProgress,
    GatheringSettlement,
    GatheringStartCommand,
    GatheringStarted,
    GatheringStateError,
    GatheringStatus,
    GatheringUserSummary,
)

SESSION_STATE = "gathering_session"
LATEST_STATE = "gathering_latest"
PITY_STATE = "gathering_pity"
SETTLEMENT_STATE = "gathering_settlement"
KINDS = ("采药", "采矿")

ACTIVITY_RETENTION = ActivityRetention(
    (SESSION_STATE, SETTLEMENT_STATE), tuple((LATEST_STATE, kind) for kind in KINDS), "采集编号",
)


@dataclass(frozen=True)
class _Mode:
    kind: str
    resource_category: str
    state_id: str
    unit_seconds: int
    maximum_units: int
    maximum_seconds: int
    active_seconds: int
    draws_per_unit: int
    quantity_per_draw: int
    maximum_participants: int
    #: 每批掉落概率（百分比）。
    drop_percent: int = 20
    #: 连续落空多少批后必出。
    pity_batches: int = 5

    def status(self) -> GatheringModeStatus:
        return GatheringModeStatus(
            self.kind,
            self.resource_category,
            self.state_id,
            self.unit_seconds,
            self.maximum_units,
            self.maximum_seconds,
            self.active_seconds,
            self.draws_per_unit,
            self.quantity_per_draw,
        )


@dataclass(frozen=True)
class _GatheringDraft:
    """一次采集里，逐位参与者那一段要用的全部输入。"""

    mode: _Mode
    owner: str
    participants: tuple[str, ...]
    pool_names: Mapping[str, str]
    public_profiles: Mapping[str, object]
    request_id: str
    session_id: str
    source: Random
    transitions: list[StateMutation]
    user_results: dict[str, dict[str, object]]
    sect_bonuses: Mapping[str, tuple[float, str]]

    unit_hits: tuple[bool, ...]
    collection_rate: float
    treasure_guards: list[StateMutation] = field(default_factory=list)
    admission_guards: list[StateMutation] = field(default_factory=list)



class GatheringService:
    """拥有采药与采矿会话、结果快照和最终结算的唯一核心边界。"""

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
        innate_treasure: InnateTreasureService,
        sect: SectService,
        progress: SectProgressService,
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
        self._sect = sect
        self._progress = progress
        self._innate_treasure = innate_treasure
        self._astral = astral
        self._initialized = False
        self._modes: dict[str, _Mode] = {}

    def initialize(self) -> GatheringStatus:
        if self._initialized:
            raise RuntimeError("采集核心已经初始化")
        if not self._innate_treasure.status().initialized:
            raise RuntimeError("先天灵宝核心必须先于采集核心启动")
        if not self._sect.status().initialized or not self._progress.status().initialized:
            raise RuntimeError("宗门及贡献等级核心必须先于采集核心启动")
        if not self._astral.status().initialized:
            raise RuntimeError("航道核心必须先于采集核心启动")
        rules = self._data.dataset("玩法规则")
        modes = {kind: _parse_mode(kind, rules.get(kind)) for kind in KINDS}
        if len({mode.state_id for mode in modes.values()}) != len(modes):
            raise JsonDataError("采药与采矿必须使用不同的行为状态")
        if {mode.resource_category for mode in modes.values()} != {"灵植", "灵矿"}:
            raise JsonDataError("采药与采矿必须分别产出灵植和灵矿")
        self._modes = modes
        self._initialized = True
        return self.status()

    def status(self) -> GatheringStatus:
        return GatheringStatus(
            self._initialized,
            tuple(self._modes[kind].status() for kind in KINDS if kind in self._modes),
        )

    def mode_status(self, kind: str) -> GatheringModeStatus:
        return self._mode(kind).status()

    @replay_after_race("command")
    async def start(
        self, command: GatheringStartCommand, *, guard_operations: tuple[DatabaseMutation, ...] = (),
    ) -> GatheringStarted:
        self._require_initialized()
        mode = self._mode(command.kind)
        owner = _user_id(command.owner_user_id)
        request_id = _require_text(command.request_id, "request_id")
        participants = _participants(
            owner, command.participant_user_ids, mode.maximum_participants
        )
        if command.seed is not None and (
            isinstance(command.seed, bool) or not isinstance(command.seed, int)
        ):
            raise TypeError("采集种子必须是整数")
        if command.started_at is not None:
            utc(command.started_at, label="采集时间", naive="reject")
        use_pity = bool(command.use_pity)
        unit_limit = 1 if use_pity else mode.maximum_units
        if command.hosting_units is not None:
            if use_pity or type(command.hosting_units) is not int or not (
                1 <= command.hosting_units <= mode.maximum_units
            ):
                raise GatheringConflictError("托管采集单位数无效")
            unit_limit = command.hosting_units
        unit_seconds = mode.active_seconds if use_pity else mode.unit_seconds
        replay = await self._start_replay(
            mode, owner, request_id, participants, command.seed, command.started_at,
            use_pity=use_pity, requested_units=unit_limit,
        )
        if replay is not None:
            return replay
        seed = (
            command.seed
            if command.seed is not None
            else _stable_seed(mode.kind, owner, request_id)
        )
        started_at = utc(command.started_at, label="采集时间", naive="reject")
        maximum_ends_at = started_at + timedelta(
            seconds=mode.maximum_seconds if use_pity else unit_seconds * unit_limit
        )
        session_id = hashlib.sha256(
            f"{mode .kind }\0{owner }\0{request_id }".encode()
        ).hexdigest()[:24]

        locations = [
            await self._location.current(game_user_id) for game_user_id in participants
        ]
        if any(
            not self._location.same_place(locations[0], value)
            for value in locations[1:]
        ):
            raise GatheringConflictError("参与用户必须位于同一空间和坐标", code="separated")
        if locations[0].space_type != "地表":
            raise GatheringConflictError("芥子空间内不能采药或采矿", code="special_space")
        location = self._world.locate(LocationQuery(xy=locations[0].xy))
        pool_names = _pool_names(location, mode.resource_category)
        if not pool_names:
            raise GatheringConflictError(
                f"当前地形没有{mode.resource_category}资源池", code="no_pool",
            )

        sect_bonuses, sect_guards = await self._sect_gathering_context(participants)
        astral_state = self._astral.current(started_at)
        collection_rate = float(astral_state.phase.effects.get("采集效率", 1.0))
        transitions = []
        user_results: dict[str, dict[str, object]] = {}
        source = random.Random(seed)
        pity_prev = None
        misses = 0
        next_misses = 0
        # 每个完整单位独立判定掉落，只有主动采集读取和写入保底。
        pity_prev = None
        misses = 0
        if use_pity:
            pity_prev = await self._database.get(
                StateAddress(owner, PITY_STATE, mode.kind)
            )
            pity_value = pity_prev.value if pity_prev is not None else {}
            misses = int(pity_value.get("连续落空", 0) or 0)
        roll = plan_drop_hits(
            source=source,
            drop_percent=mode.drop_percent,
            pity_batches=mode.pity_batches,
            unit_limit=unit_limit,
            use_pity=use_pity,
            misses=misses,
        )
        unit_hits = roll.unit_hits
        next_misses = roll.next_misses
        pity_triggered = roll.triggered
        hit = unit_hits[0] if use_pity else False
        public_profiles = {
            value.game_user_id: value
            for value in await self._character.public_profiles(participants)
        }
        draft = _GatheringDraft(
            mode,
            owner,
            participants,
            pool_names,
            public_profiles,
            request_id,
            session_id,
            source,
            transitions,
            user_results,
            sect_bonuses,
            unit_hits,
            collection_rate,
        )
        total_units = await self._plan_gathering_participants(draft)
        if use_pity and hit and not _has_gathering_item(user_results):
            next_misses = min(misses + 1, mode.pity_batches)
        companion_count = sum(
            1 for result in user_results.values() if result.get("道侣相助")
        )

        place_name = (
            location.location_name or f"{location .region }·{location .terrain }"
        )
        session_value = {
            "玩法": mode.kind,
            "开始请求": request_id,
            "发起者": owner,
            "参与用户": list(participants),
            "地点": place_name,
            "坐标": list(location.xy),
            "地形": location.terrain,
            "资源类别": mode.resource_category,
            "资源池": list(pool_names),
            "采集单位": total_units,
            "同行道侣数": companion_count,
            "托管单位秒数": mode.unit_seconds,
            "最多单位数": unit_limit,
            "单位时长秒数": unit_seconds,
            "启用主动保底": use_pity,
            "开始时间": started_at.isoformat(),
            "航道": {
                "编号": astral_state.phase.phase_id,
                "名称": astral_state.phase.name,
                "采集效率": collection_rate,
            },
            "最晚结束时间": maximum_ends_at.isoformat(),
            "种子": seed,
            "主动单位秒数": mode.active_seconds,
            "保底剩余": max(0, mode.pity_batches - next_misses) if use_pity else 0,
            # 不参与保底的一次（托管）不是「触发保底」，别把它说成发生过。
            "保底触发": pity_triggered,
            "用户结果": user_results,
        }
        operations: list[DatabaseMutation] = [
            *(LocationMutation(value.game_user_id, value.xy, value.version,
                               value.space_type, value.space_id, check_only=True)
              for value in locations),
            StateMutation(owner, SESSION_STATE, session_id, session_value, 0),
            *(plan.mutation for plan in transitions),
            *draft.treasure_guards,
            *sect_guards,
        ]
        for game_user_id in participants:
            previous = await self._database.get(
                StateAddress(game_user_id, LATEST_STATE, mode.kind)
            )
            operations.append(
                StateMutation(
                    game_user_id,
                    LATEST_STATE,
                    mode.kind,
                    {"玩法": mode.kind, "发起者": owner, "采集编号": session_id},
                    previous.version if previous else 0,
                )
            )
        if use_pity:
            operations.append(
                StateMutation(
                    owner,
                    PITY_STATE,
                    mode.kind,
                    {"玩法": mode.kind, "连续落空": next_misses},
                    pity_prev.version if pity_prev is not None else 0,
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
                    business_type=f"{mode .kind }开始",
                    operations=tuple(operations),
                    payload={"采集编号": session_id, "参与用户": list(participants)},
                )
            )
        except (StateConflictError, IdempotencyConflictError, PlayerStateConflictError) as exc:
            raise GatheringConflictError(str(exc)) from exc
        return GatheringStarted(
            mode.kind,
            session_id,
            place_name,
            location.terrain,
            len(participants),
            total_units,
            started_at,
            maximum_ends_at,
            receipt.replayed,
            companion_count=companion_count,
            character_count=len(participants),
            active_seconds=mode.active_seconds,
            pity_remaining=max(0, mode.pity_batches - next_misses) if use_pity else 0,
            pity_triggered=pity_triggered,
        )

    async def _plan_gathering_participants(self, draft: _GatheringDraft) -> int:
        """逐位参与者算采集结果，返回总单位数；只写进 user_results，不改别处。"""
        total_units = 0

        for game_user_id in draft.participants:
            try:
                draft.admission_guards.extend(await self._player_state.plan_guard(
                    game_user_id, "空闲或托管且可行动",
                ))
            except PlayerStateConflictError as exc:
                name = draft.public_profiles.get(game_user_id)
                raise GatheringConflictError(
                    f"{name.name if name else '有参与用户'}无法开始{draft.mode.kind}:{exc}"
                ) from exc
            draft.transitions.append(
                await self._player_state.plan_transition(
                    StateTransitionCommand(
                        game_user_id=game_user_id,
                        request_id=draft.request_id,
                        state_type="行为",
                        target_state_id=draft.mode.state_id,
                        context={
                            "采集编号": draft.session_id,
                            "发起者": draft.owner,
                            "参与人数": len(draft.participants),
                        },
                    )
                )
            )
            profile = await self._character.profile(game_user_id)
            companion_id, companion_name = await self._assisting_companion(game_user_id)
            unit_count = 1 + int(bool(companion_name))
            total_units += unit_count
            gathering_multiplier, grade_floor = draft.sect_bonuses[game_user_id]
            treasure_ratio = 0.0
            activation: dict[str, str] | None = None
            active_treasure, treasure_guard = await self._innate_treasure.plan_active(game_user_id)
            draft.treasure_guards.append(treasure_guard)
            if (
                active_treasure is not None
                and active_treasure.effect.node == "采集开始"
            ):
                effect = active_treasure.effect
                applies = (
                    effect.ability == "提高通用采集"
                    or (effect.ability == "提高采药" and draft.mode.kind == "采药")
                    or (effect.ability == "提高采矿" and draft.mode.kind == "采矿")
                )
                if applies:
                    treasure_ratio = float(effect.values["比例"])
                    activation = {
                        "编号": active_treasure.treasure_id,
                        "名称": active_treasure.name,
                        "权柄": active_treasure.authority,
                    }
            draft.user_results[game_user_id] = {
                "人物": profile.name,
                "道侣相助": companion_name,
                "道侣编号": companion_id,
                "采集单位": unit_count,
                "宗门采集倍率": gathering_multiplier,
                "灵宝增益比例": treasure_ratio,
                "先天灵宝": activation,
                "预定收获": self._precompute_items(
                    draft.mode,
                    draft.pool_names,
                    unit_count,
                    draft.source,
                    gathering_multiplier,
                    grade_floor,
                    draft.unit_hits,
                    draft.collection_rate,
                ),
            }

        return total_units

    async def progress(
        self,
        kind: str,
        game_user_id: str,
        *,
        now: datetime | None = None,
    ) -> GatheringProgress:
        mode = self._mode(kind)
        normalized_user_id = _user_id(game_user_id)
        ref = await self._session_for(mode, normalized_user_id)
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        settlement = await self._database.get(
            StateAddress(owner, SETTLEMENT_STATE, session_id)
        )
        current = utc(now, label="采集时间", naive="reject")
        started = parse_time(session.get("开始时间"), "采集.开始时间", _require_text, GatheringStateError)
        maximum_ends = parse_time(session.get("最晚结束时间"), "采集.最晚结束时间", _require_text, GatheringStateError)
        if settlement is None:
            completed = _completed_units(session, started, current)
            settled = False
            remaining = max(0, math.ceil((maximum_ends - current).total_seconds()))
        else:
            completed = _settled_units(settlement.value)
            settled = True
            remaining = 0
        results = _require_mapping(session.get("用户结果"), "采集.用户结果")
        own = _require_mapping(results.get(normalized_user_id), "采集.本人结果")
        own_items = _apply_treasure_bonus(
            _unlocked_items(own.get("预定收获"), completed),
            _ratio(own.get("灵宝增益比例"), "采集.灵宝增益比例"),
        )
        group_quantity = sum(
            item.quantity
            for value in results.values()
            for item in _apply_treasure_bonus(
                _unlocked_items(
                    _require_mapping(value, "采集.用户结果[]").get("预定收获"),
                    completed,
                ),
                _ratio(
                    _require_mapping(value, "采集.用户结果[]").get("灵宝增益比例"),
                    "采集.灵宝增益比例",
                ),
            )
        )
        return GatheringProgress(
            mode.kind,
            session_id,
            _require_text(session.get("地点"), "采集.地点"),
            _require_text(session.get("地形"), "采集.地形"),
            len(_require_texts(session.get("参与用户"), "采集.参与用户")),
            remaining,
            current >= maximum_ends,
            settled,
            normalized_user_id == owner and not settled,
            group_quantity,
            own_items,
            _nonnegative_int(session.get("同行道侣数"), "采集.同行道侣数"),
            labor_count=_require_positive_int(session.get("采集单位"), "采集.采集单位"),
        )

    @replay_after_race()
    async def settle(
        self,
        kind: str,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
        expected_session_id: str | None = None,
    ) -> GatheringSettlement:
        mode = self._mode(kind)
        normalized_user_id = _user_id(game_user_id)
        request_id = _require_text(request_id, "request_id")
        committed = await self._database.committed_transaction(normalized_user_id, request_id)
        if committed is not None:
            if committed.receipt.business_type != f"{mode.kind}结束":
                raise GatheringConflictError("请求编号已经用于其他操作")
            original_session = _require_text(committed.payload.get("采集编号"), "采集回执.采集编号")
            if expected_session_id is not None and original_session != expected_session_id:
                raise GatheringConflictError("请求编号已经用于其他采集会话")
            record = await self._database.get(StateAddress(normalized_user_id, SETTLEMENT_STATE, original_session))
            if record is None:
                raise GatheringStateError("原采集结算记录不存在")
            labor_count = record.value.get("采集单位")
            if labor_count is None:
                original = await self._database.get(
                    StateAddress(normalized_user_id, SESSION_STATE, original_session)
                )
                if original is None:
                    raise GatheringStateError("原采集会话不存在")
                labor_count = original.value.get("采集单位")
            return self._settlement(
                original_session, record.value, labor_count=labor_count, replayed=True
            )
        ref = await self._session_for(
            mode, normalized_user_id, require_active=False
        )
        owner, session_id, session = ref.owner, ref.session_id, ref.value
        if expected_session_id is not None and session_id != expected_session_id:
            raise GatheringConflictError("当前采集会话已经变化")
        if normalized_user_id != owner:
            raise GatheringLeaderRequiredError(f"本次{mode.kind}由领队统一结束")
        existing = await self._database.get(
            StateAddress(owner, SETTLEMENT_STATE, session_id)
        )
        if existing is not None:
            raise GatheringInactiveError(
                f"本次{mode .kind }已经结算,当前没有进行中的{mode .kind }"
            )
        await self._require_active(mode, normalized_user_id, session_id)
        settled_at = utc(now, label="采集时间", naive="reject")
        started_at = parse_time(session.get("开始时间"), "采集.开始时间", _require_text, GatheringStateError)
        completed = _completed_units(session, started_at, settled_at)
        participants = _require_texts(session.get("参与用户"), "采集.参与用户")
        raw_results = _require_mapping(session.get("用户结果"), "采集.用户结果")
        operations: list[StateMutation] = []
        summaries: list[dict[str, object]] = []
        for participant in participants:
            state_snapshot = await self._player_state.current(participant)
            behavior = state_snapshot.states["行为"] if state_snapshot else None
            if (behavior is None or behavior.state_id != mode.state_id
                    or str(behavior.context.get("采集编号") or "") != session_id):
                raise GatheringConflictError("参与者采集会话已经变化")
            raw = _require_mapping(
                raw_results.get(participant), f"采集.用户结果.{participant }"
            )
            items = _apply_treasure_bonus(
                _unlocked_items(raw.get("预定收获"), completed),
                _ratio(raw.get("灵宝增益比例"), "采集.灵宝增益比例"),
            )
            inventory = await self._asset.plan_inventory_changes(
                participant,
                tuple(
                    InventoryAdjustment(
                        item.item_id,
                        item.grade_id,
                        item.quantity,
                    )
                    for item in items
                ),
            )
            operations.extend(inventory.operations)
            operations.append(
                (await self._player_state.plan_finish_behavior(participant, snapshot=state_snapshot)).mutation
            )
            summaries.append(
                {
                    "用户": participant,
                    "人物": _require_text(raw.get("人物"), "采集.人物"),
                    "道侣相助": str(raw.get("道侣相助") or ""),
                    "道侣编号": str(raw.get("道侣编号") or ""),
                    "收获": [
                        {
                            "编号": item.item_id,
                            "品级": item.grade_id,
                            "数量": item.quantity,
                        }
                        for item in items
                    ],
                    "先天灵宝": raw.get("先天灵宝"),
                    "灵宝增益比例": raw.get("灵宝增益比例"),
                }
            )
        settlement_value = {
            "玩法": mode.kind,
            "地点": session["地点"],
            "地形": session["地形"],
            "结算单位": completed,
            "最多单位数": session.get("最多单位数", session.get("最多轮数")),
            "采集单位": _require_positive_int(session.get("采集单位"), "采集.采集单位"),
            "参与用户": list(participants),
            "用户结果": summaries,
            "结束时间": settled_at.isoformat(),
        }
        operations.append(
            StateMutation(owner, SETTLEMENT_STATE, session_id, settlement_value, 0)
        )
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id=owner,
                    request_id=_require_text(request_id, "request_id"),
                    business_type=f"{mode .kind }结束",
                    operations=tuple(operations),
                    payload={"采集编号": session_id, "结算单位": completed},
                )
            )
        except (StateConflictError, IdempotencyConflictError) as exc:
            raise GatheringConflictError(str(exc)) from exc
        return self._settlement(
            session_id, settlement_value,
            labor_count=settlement_value["采集单位"], replayed=receipt.replayed,
        )

    async def _assisting_companion(self, game_user_id: str) -> tuple[str, str]:
        active = await self._companion.active(game_user_id)
        if active is None:
            return "", ""
        instance = await self._companion.instance(game_user_id, active.companion_id)
        if instance is None:
            raise GatheringStateError("同行道侣缺少实例")
        health = _require_number(instance.resources.get("血气"), "同行道侣.血气")
        if health <= 0:
            return "", ""
        definition = self._companion.definition(active.companion_id)
        return definition.companion_id, definition.name

    def _precompute_items(
        self,
        mode: _Mode,
        pool_names: tuple[str, ...],
        unit_count: int,
        source: random.Random,
        multiplier: float = 1.0,
        grade_floor: str = "01",
        unit_hits: tuple[bool, ...] = (True,),
        collection_rate: float = 1.0,
    ) -> list[dict[str, object]]:
        result: list[dict[str, object]] = []
        for unit, hit in enumerate(unit_hits, start=1):
            if not hit:
                continue
            draws = self._pool.draw(
                PoolRequest(
                    section="基础物品",
                    count=unit_count * mode.draws_per_unit,
                    mode=ALLOW_REPEATS,
                    file_ids=pool_names,
                    seed=source.getrandbits(64),
                )
            )
            for entry in draws.entries:
                record = self._data.entity_record("基础物品", entry.entity_id)
                if record.number_category != mode.resource_category:
                    raise GatheringStateError(
                        f"{mode.kind}资源池混入{record.number_category}:{entry.entity_id}"
                    )
                grade = self._asset.draw_drop_grade(seed=source.getrandbits(64))
                if self._asset.grade(grade_floor).order > grade.order:
                    grade = self._asset.grade(grade_floor)
                quantity = _scaled_quantity(
                    mode.quantity_per_draw,
                    multiplier * collection_rate,
                    source,
                )
                if quantity <= 0:
                    continue
                result.append(
                    {
                        "轮次": unit,
                        "编号": entry.entity_id,
                        "品级": grade.grade_id,
                        "数量": quantity,
                    }
                )
        return result

    async def _sect_gathering_context(
        self, participants: tuple[str, ...],
    ) -> tuple[dict[str, tuple[float, str]], tuple[DatabaseMutation, ...]]:
        """同宗只读一次等级；把成员与贡献来源一起绑定到开始事务。"""
        memberships = dict(zip(participants, await self._sect.membership_many(participants)))
        sources = dict(memberships)
        bonuses = {user: (1.0, "01") for user in participants}
        guards: list[DatabaseMutation] = []
        sect_ids = tuple(dict.fromkeys(row.sect_id for row in memberships.values() if row))
        for sect_id in sect_ids:
            entity = await self._database.get_shared_entity("宗门", sect_id)
            if entity is None:
                raise GatheringConflictError("宗门已经变化,请重新开始采集")
            members = await self._sect.members(sect_id)
            for user, membership in memberships.items():
                if membership is not None and membership.sect_id == sect_id and membership not in members:
                    raise GatheringConflictError("宗门成员已经变化,请重新开始采集")
            for member in members:
                if member.game_user_id in sources and sources[member.game_user_id] != member:
                    raise GatheringConflictError("宗门成员已经变化,请重新开始采集")
                sources[member.game_user_id] = member
            contributions = await self._database.get_many(tuple(
                StateAddress(member.game_user_id, "character", "main") for member in members
            ))
            if len(contributions) != len(members):
                raise GatheringStateError("宗门成员缺少人物主体")
            guards.extend(StateMutation(
                row.address.game_user_id, "character", "main", row.value, row.version,
                check_only=True,
            ) for row in contributions)
            guards.append(SharedEntityMutation(
                "宗门", sect_id, entity.value, entity.version, check_only=True,
            ))
            snapshot = await self._progress.snapshot(sect_id)
            floor = ("04" if snapshot.level >= 15 else "03" if snapshot.level >= 10
                     else "02" if snapshot.level >= 5 else "01")
            for user, membership in memberships.items():
                if membership is not None and membership.sect_id == sect_id:
                    bonuses[user] = (snapshot.gathering_multiplier, floor)
        guards.extend(SharedMemberMutation(
            "宗门", user, member.sect_id if member else None,
            member.role if member else "", member.join_order if member else 0,
            member.version if member else 0, check_only=True,
        ) for user, member in sources.items())
        return bonuses, tuple(guards)

    async def committed_start(self, kind: str, game_user_id: str, request_id: str) -> GatheringStarted | None:
        """玩法重新解析当前同行之前，先只读回放原开始事实。"""
        self._require_initialized()
        return await self._start_replay(self._mode(kind), _user_id(game_user_id), _require_text(request_id, "request_id"))

    async def _start_replay(
        self, mode: _Mode, owner: str, request_id: str,
        requested_participants: tuple[str, ...] | None = None,
        seed: int | None = None, started_at: datetime | None = None,
        *, use_pity: bool | None = None, requested_units: int | None = None,
    ) -> GatheringStarted | None:
        committed = await self._database.committed_transaction(owner, request_id)
        if committed is not None and committed.receipt.business_type != f"{mode.kind}开始":
            raise GatheringConflictError("请求编号已经用于其他操作")
        if committed is None:
            return None
        session_id = _require_text(committed.payload.get("采集编号"), "采集回执.采集编号")
        session = await self._database.get(StateAddress(owner, SESSION_STATE, session_id))
        if session is None:
            raise GatheringStateError("原采集会话不存在")
        raw = session.value
        if (raw.get("开始请求") != request_id or raw.get("发起者") != owner
                or raw.get("玩法") != mode.kind):
            raise GatheringConflictError("请求编号与原采集会话不一致")
        participants = _require_texts(raw.get("参与用户"), "采集.参与用户")
        if ((requested_participants is not None and requested_participants != participants)
                or (seed is not None and seed != raw.get("种子"))
                or (use_pity is not None and "启用主动保底" in raw
                    and use_pity != raw["启用主动保底"])
                or (requested_units is not None and "单位时长秒数" in raw
                    and requested_units != raw.get("最多单位数"))
                or (started_at is not None
                    and utc(started_at, label="采集时间", naive="reject")
                    != parse_time(raw.get("开始时间"), "采集.开始时间",
                                  _require_text, GatheringStateError))):
            raise GatheringConflictError("请求编号已经用于其他采集参数")
        units = _require_positive_int(raw.get("采集单位"), "采集.采集单位")
        return GatheringStarted(
            mode.kind,
            session_id,
            _require_text(raw.get("地点"), "采集.地点"),
            _require_text(raw.get("地形"), "采集.地形"),
            len(participants),
            units,
            parse_time(raw.get("开始时间"), "采集.开始时间", _require_text, GatheringStateError),
            parse_time(raw.get("最晚结束时间"), "采集.最晚结束时间", _require_text, GatheringStateError),
            True,
            companion_count=_nonnegative_int(raw.get("同行道侣数"), "采集.同行道侣数"),
            character_count=len(participants),
            active_seconds=_nonnegative_int(
                raw.get("主动单位秒数", raw.get("主动秒数")), "采集.主动单位秒数"
            ),
            pity_remaining=_nonnegative_int(raw.get("保底剩余"), "采集.保底剩余"),
            pity_triggered=bool(raw.get("保底触发")),
        )

    async def _session_for(
        self, mode: _Mode, game_user_id: str, *, require_active: bool = True
    ) -> GatheringSession:
        latest = await self._database.get(
            StateAddress(game_user_id, LATEST_STATE, mode.kind)
        )
        if latest is None:
            if await self._gathering_behavior(mode, game_user_id) is not None:
                raise GatheringStateError("采集中缺少最近采集记录")
            raise GatheringInactiveError(f"当前没有可查看的{mode.kind}")
        value = _require_mapping(latest.value, f"最近{mode .kind }")
        if _require_text(value.get("玩法"), f"最近{mode .kind }.玩法") != mode.kind:
            raise GatheringStateError("最近采集玩法与状态键不一致")
        owner = _require_text(value.get("发起者"), f"最近{mode .kind }.发起者")
        session_id = _require_text(value.get("采集编号"), f"最近{mode .kind }.采集编号")
        session = await self._database.get(
            StateAddress(owner, SESSION_STATE, session_id)
        )
        if session is None:
            raise GatheringStateError("采集会话不存在")
        if _require_text(session.value.get("玩法"), "采集.玩法") != mode.kind:
            raise GatheringStateError("采集会话玩法不匹配")
        if require_active:
            await self._require_active(mode, game_user_id, session_id)
        return GatheringSession(owner, session_id, session.value)

    async def _gathering_behavior(self, mode: _Mode, game_user_id: str) -> StateSlot | None:
        state = await self._player_state.current(game_user_id)
        behavior = state.states.get("行为") if state is not None else None
        return behavior if behavior is not None and behavior.state_id == mode.state_id else None

    async def _require_active(self, mode: _Mode, game_user_id: str, session_id: str) -> None:
        behavior = await self._gathering_behavior(mode, game_user_id)
        if behavior is None:
            raise GatheringInactiveError(f"当前没有进行中的{mode.kind}")
        if str(behavior.context.get("采集编号") or "").strip() != session_id:
            raise GatheringStateError("当前行为与最近采集不一致")

    def _settlement(
        self,
        session_id: str,
        value: Mapping[str, object],
        *,
        replayed: bool,
        labor_count: object,
    ) -> GatheringSettlement:
        users = tuple(
            _user_summary(_require_mapping(raw, "采集结算.用户结果[]"))
            for raw in _require_sequence(value.get("用户结果"), "采集结算.用户结果")
        )
        return GatheringSettlement(
            _require_text(value.get("玩法"), "采集结算.玩法"),
            session_id,
            _require_text(value.get("地点"), "采集结算.地点"),
            _require_text(value.get("地形"), "采集结算.地形"),
            len(_require_texts(value.get("参与用户"), "采集结算.参与用户")),
            sum(item.quantity for user in users for item in user.items),
            users,
            parse_time(value.get("结束时间"), "采集结算.结束时间", _require_text, GatheringStateError),
            replayed,
            labor_count=_require_positive_int(labor_count, "采集结算.采集单位"),
            completed_units=_settled_units(value),
        )

    def _mode(self, kind: str) -> _Mode:
        self._require_initialized()
        normalized = str(kind or "").strip()
        try:
            return self._modes[normalized]
        except KeyError as exc:
            raise ValueError(f"未知采集玩法:{normalized or '<空>'}") from exc

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("采集核心尚未初始化")


def _parse_mode(kind: str, value: object) -> _Mode:
    rules = require_mapping(value, f"规则/玩法/{kind }.json")
    seconds = positive_int(
        rules.get("托管单位秒数", rules.get("每轮秒数")),
        f"{kind }.托管单位秒数",
    )
    maximum = positive_int(
        rules.get("最多单位数", rules.get("最多轮数")),
        f"{kind }.最多单位数",
    )
    duration = positive_int(rules.get("持续秒数"), f"{kind }.持续秒数")
    active_seconds = positive_int(
        rules.get("主动单位秒数", rules.get("主动秒数")),
        f"{kind }.主动单位秒数",
    )
    if active_seconds > duration:
        raise JsonDataError(f"{kind }主动单位秒数不能超过持续秒数")
    participants = positive_int(rules.get("参与用户上限"), f"{kind }.参与用户上限")
    if seconds * maximum != duration:
        raise JsonDataError(f"{kind }持续秒数必须等于托管单位秒数乘最多单位数")
    expected = {
        "允许提前结束": True,
        "提前结束单位数": "向下取整",
        "品级来源": "随机奖励",
    }
    if any(
        rules.get(key) != expected_value for key, expected_value in expected.items()
    ):
        raise JsonDataError(f"{kind }提前结束或品级来源不符合采集契约")
    companion = require_mapping(rules.get("同行道侣"), f"{kind }.同行道侣")
    if companion != {
        "方式": "相助",
        "每名玩家上限": 1,
        "血气要求": "大于0",
    }:
        raise JsonDataError(f"{kind }同行道侣必须按有血气的一名道侣相助")
    settlement = require_mapping(rules.get("结算"), f"{kind }.结算")
    if settlement != {
        "归属": "所属玩家纳戒",
        "时机": "结束时一次写入",
        "参与用户分别结算": True,
    }:
        raise JsonDataError(f"{kind }结算必须分别写入所属玩家纳戒")
    drop_percent = rules.get("每批掉落概率", 20)
    if (
        isinstance(drop_percent, bool)
        or not isinstance(drop_percent, int)
        or not 0 <= drop_percent <= 100
    ):
        raise JsonDataError(f"{kind }.每批掉落概率必须是 0-100 的整数")
    pity_batches = rules.get("连续落空保底", 5)
    if isinstance(pity_batches, bool) or not isinstance(pity_batches, int) or pity_batches < 1:
        raise JsonDataError(f"{kind }.连续落空保底必须是正整数")
    return _Mode(
        kind,
        nonempty_text(rules.get("资源类别"), f"{kind }.资源类别"),
        nonempty_text(rules.get("行为状态"), f"{kind }.行为状态"),
        seconds,
        maximum,
        duration,
        active_seconds,
        positive_int(
            rules.get("每劳动力抽取次数", rules.get("每单位每轮抽取次数")),
            f"{kind }.每劳动力抽取次数",
        ),
        positive_int(rules.get("每次物品数量"), f"{kind }.每次物品数量"),
        participants,
        drop_percent,
        pity_batches,
    )


def _pool_names(location: LocationView, resource_category: str) -> tuple[str, ...]:
    if resource_category == "灵植":
        return location.plant_pool
    if resource_category == "灵矿":
        return location.mineral_pool
    raise JsonDataError(f"未知采集资源类别:{resource_category }")


def _user_summary(value: Mapping[str, object]) -> GatheringUserSummary:
    activation = value.get("先天灵宝")
    ratio = (
        _ratio(value["灵宝增益比例"], "采集结算.灵宝增益比例")
        if activation is not None and "灵宝增益比例" in value else None
    )
    return GatheringUserSummary(
        _require_text(value.get("用户"), "采集结算.用户"),
        _require_text(value.get("人物"), "采集结算.人物"),
        str(value.get("道侣相助") or ""),
        tuple(
            GatheredItem(
                _require_text(row.get("编号"), "采集结算.收获.编号"),
                _require_text(row.get("品级"), "采集结算.收获.品级"),
                _require_positive_int(row.get("数量"), "采集结算.收获.数量"),
            )
            for row in (
                _require_mapping(raw, "采集结算.收获[]")
                for raw in _require_sequence(
                    value.get("收获"), "采集结算.收获", allow_empty=True
                )
            )
        ),
        _payload_activation(activation, ratio),
        assisting_companion_id=str(value.get("道侣编号") or ""),
        treasure_ratio=ratio,
    )


def _completed_units(
    session: Mapping[str, object], started: datetime, current: datetime
) -> int:
    elapsed = max(0, int((current - started).total_seconds()))
    if "单位时长秒数" in session:
        seconds = _require_positive_int(session["单位时长秒数"], "采集.单位时长秒数")
        maximum = _require_positive_int(session.get("最多单位数"), "采集.最多单位数")
    elif "每轮秒数" in session:
        seconds = _require_positive_int(session["每轮秒数"], "采集.每轮秒数")
        maximum = _require_positive_int(session.get("最多轮数"), "采集.最多轮数")
    else:
        # 切换单位模型期间只预抽了一次，按原会话口径回收。
        return int(current > started)
    return min(maximum, elapsed // seconds)


def _settled_units(settlement: Mapping[str, object]) -> int:
    return _nonnegative_int(
        settlement.get("结算单位", settlement.get("完成轮数")), "采集结算.结算单位"
    )


def _unlocked_items(value: object, completed_units: int) -> tuple[GatheredItem, ...]:
    totals: dict[tuple[str, str], int] = {}
    for raw in _require_sequence(value, "采集.预定收获", allow_empty=True):
        row = _require_mapping(raw, "采集.预定收获[]")
        if (
            _require_positive_int(row.get("轮次"), "采集.预定收获.轮次")
            > completed_units
        ):
            continue
        key = (
            _require_text(row.get("编号"), "采集.预定收获.编号"),
            _require_text(row.get("品级"), "采集.预定收获.品级"),
        )
        totals[key] = totals.get(key, 0) + _require_positive_int(
            row.get("数量"), "采集.预定收获.数量"
        )
    return tuple(
        GatheredItem(item_id, grade_id, quantity)
        for (item_id, grade_id), quantity in sorted(totals.items())
    )


def _apply_treasure_bonus(
    items: tuple[GatheredItem, ...], ratio: float
) -> tuple[GatheredItem, ...]:
    if ratio <= 0:
        return items
    return tuple(
        GatheredItem(
            item.item_id,
            item.grade_id,
            item.quantity + max(MINIMUM_TREASURE_BONUS, math.ceil(item.quantity * ratio)),
        )
        for item in items
    )


def _payload_activation(value: object, ratio: float | None) -> InnateTreasureActivation | None:
    if value is None and ratio is None:
        return None
    label = "采集结算.先天灵宝"
    raw = _require_mapping(value, label)
    return InnateTreasureActivation(
        _require_text(raw.get("编号"), f"{label}.编号"),
        _require_text(raw.get("名称"), f"{label}.名称"),
        _require_text(raw.get("权柄"), f"{label}.权柄"),
        _require_text(raw.get("结果"), f"{label}.结果") if ratio is None else "",
    )


def _participants(owner: str, values: tuple[str, ...], maximum: int) -> tuple[str, ...]:
    return participants(owner, values, maximum, "采集", _user_id)


def _stable_seed(kind: str, owner: str, request_id: str) -> int:
    return int.from_bytes(
        hashlib.sha256(f"{kind }\0{owner }\0{request_id }".encode()).digest()[:8]
    )


def _require_mapping(value: object, label: str) -> Mapping[str, object]:
    return require_mapping(value, label, error=GatheringStateError)


def _require_sequence(
    value: object, label: str, *, allow_empty: bool = False
) -> Sequence[object]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise GatheringStateError(f"{label }必须是数组")
    if not allow_empty and not value:
        raise GatheringStateError(f"{label }不能为空")
    return value


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    return tuple(
        _require_text(raw, f"{label }[]") for raw in _require_sequence(value, label)
    )


def _require_text(value: object, label: str) -> str:
    return nonempty_text(value, label, error=GatheringStateError)


def _user_id(value: object) -> str:
    """取有效的 user_id：非空文本（去空白），否则抛 ValueError。逻辑在 data/fields.py 一份。"""
    return nonempty_text(value, "game_user_id", error=ValueError)


def _require_positive_int(value: object, label: str) -> int:
    return positive_int(value, label, error=GatheringStateError)


def _nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=GatheringStateError)


def _require_number(value: object, label: str) -> int | float:
    return number(value, label, error=GatheringStateError, preserve=True)


def _ratio(value: object, label: str) -> float:
    number = float(_require_number(value, label))
    if not 0 <= number <= 1:
        raise GatheringStateError(f"{label }必须在0至1之间")
    return number


def _has_gathering_item(results: Mapping[str, object]) -> bool:
    for value in results.values():
        row = value if isinstance(value, Mapping) else {}
        items = row.get("预定收获")
        if isinstance(items, Sequence) and not isinstance(items, (str, bytes)):
            if any(
                isinstance(item, Mapping) and int(item.get("数量", 0) or 0) > 0
                for item in items
            ):
                return True
    return False


def _scaled_quantity(value: int, multiplier: float, source: random.Random) -> int:
    scaled = value * multiplier
    quantity = int(scaled)
    fraction = scaled - quantity
    if fraction and source.random() < fraction:
        quantity += 1
    return quantity


__all__ = ["GatheringService"]
