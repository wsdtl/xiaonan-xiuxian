"""生育：道侣生育与玩家求子，共用一次事务结算。

两条路的分工见 文档/设计/基础玩法规则.md「生育与求子」：
- 道侣生育：玩家 ↔ NPC 道侣，对象就是当前同行道侣；
- 求子：玩家 ↔ 玩家，两位异性、双方同意（异步请求），孩子归求方、被求者不留记录。

求子请求本身住在非资产日志库（见 store.py）：它只活很短一段时间，过期即失效，
不进玩家存档、不占角色服务的写入权。
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Mapping
from dataclasses import asdict

from plugins.xiuxian.game.core.asset import AssetService, InventoryAdjustment, InventoryChangeError, InventoryInsufficientError
from plugins.xiuxian.game.core.bloodline import BloodlineService, GenderDefinition
from plugins.xiuxian.game.core.character import CharacterNotFoundError, CharacterService
from plugins.xiuxian.game.core.companion import CompanionService, CompanionStateError, CompanionCultivationError, NoActiveCompanionError
from plugins.xiuxian.game.core.data import JsonDataService, JsonDataError, positive_int, strict_text
from plugins.xiuxian.game.core.database import (
    DatabaseService,
    StateAddress,
    StateMutation,
    LocationMutation,
    StateConflictError,
    IdempotencyConflictError,
    TransactionCommand,
    runtime_log_database_path,
    replay_after_race,
)
from plugins.xiuxian.game.core.location import LocationError, LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.world import LocationQuery, WorldService

from .failures import (
    BothLifeLimited, BothPlaceLimited, BirthRequestConflict, BirthStateChanged, BirthStateLimited, BirthUnknown, CannotChooseSelf, CompanionLifeShort, ExistingRequest, GenderLimited, GenealogyFull, MissingTarget, NoBirthMedicine, NoCompanion, NoRequest, NotCreated, PlaceLimited, RequestExpired, RequestHandled, RequestOwner, RequestProcessing, SelfLifeShort, TargetAway, TargetLifeShort, TargetPlaceLimited, TraitLimit,
)
from .contracts import (
    BirthAsk,
    BirthDeniedError,
    BirthRequestView,
    BirthRespond,
    BirthResult,
    BirthView,
    HunpeiError,
    Newborn,
)
from .store import PENDING, PROCESSING, REFUSED, REQUEST_STATE, PENDING_STATE, BirthRequestStore

#: 生育/求子各自的地点功能名；两者都在妇产科医院。
BIRTH_FUNCTION = "生育"
ASK_FUNCTION = "求子"


def _operation_error(error: Exception) -> HunpeiError:
    if isinstance(error, InventoryInsufficientError):
        return NoBirthMedicine()
    if isinstance(error, NoActiveCompanionError):
        return NoCompanion()
    if isinstance(error, IdempotencyConflictError):
        return BirthRequestConflict()
    if isinstance(error, StateConflictError):
        return BirthStateChanged()
    if isinstance(error, PlayerStateError):
        return BirthStateLimited()
    return BirthUnknown()


class HunpeiFeature:
    """组合核心服务完成生育，不持有第二份关系状态。"""

    def __init__(
        self,
        data: JsonDataService,
        character: CharacterService,
        companion: CompanionService,
        database: DatabaseService,
        bloodline: BloodlineService,
        asset: AssetService,
        location: LocationService,
        player_state: PlayerStateService,
        world: WorldService,
    ) -> None:
        self._data = data
        self._character = character
        self._companion = companion
        self._database = database
        self._bloodline = bloodline
        self._asset = asset
        #: 核心位置与世界：只问「现在站在哪个地点功能上/附近有谁」。
        self._location = location
        self._player_state = player_state
        self._world = world
        #: 求子请求的日志库存储（非资产；过期即失效）；住本玩法内部，不由组合根代建。
        self._requests = BirthRequestStore(runtime_log_database_path())
        self._initialized = False
        self._limit = 0
        self._ask_seconds = 0
        self._medicine_code = ""
        self._medicine_cost = 0
        self._random = random.SystemRandom()
        #: 性别定义：父方/母方与 G6 奇偶映射都来自 data/角色/定义/性别.json。
        self._genders: GenderDefinition | None = None

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("婚配玩法微服务已经初始化")
        for ready, label in (
            (self._character.status().initialized, "角色核心"),
            (self._companion.status().initialized, "道侣核心"),
            (self._database.status().initialized, "数据库核心"),
            (self._bloodline.status().initialized, "血脉核心"),
            (self._world.status().initialized, "世界核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于婚配玩法启动")
        self._genders = self._bloodline.gender_definition()
        rule_block = self._data.dataset("婚配规则")
        body = rule_block.get("婚配")
        if not isinstance(body, Mapping):
            raise RuntimeError("婚配规则数据集缺少[婚配]块")
        self._limit = positive_int(body.get("每代胎数上限"), "婚配.每代胎数上限")
        # 两个地点功能各自有配置；生育丹必须同编号、同消耗。
        birth_gate = self._world.feature_config(BIRTH_FUNCTION)
        ask_gate = self._world.feature_config(ASK_FUNCTION)
        self._medicine_code = str(birth_gate.get("丹药") or "")
        self._medicine_cost = int(birth_gate.get("每次消耗") or 0)
        if (
            str(ask_gate.get("丹药") or "") != self._medicine_code
            or int(ask_gate.get("每次消耗") or 0) != self._medicine_cost
        ):
            raise RuntimeError("生育与求子的生育丹配置不一致")
        ask = body.get("求子")
        if not isinstance(ask, Mapping):
            raise RuntimeError("婚配规则缺少[求子]块")
        self._ask_seconds = positive_int(ask.get("有效秒数"), "婚配.求子.有效秒数")
        self._database.register_temporary(
            state_types=(REQUEST_STATE, PENDING_STATE), business_types=("发起求子",),
        )
        self._requests.initialize()
        self._initialized = True

    def limit(self) -> int:
        """每代胎数上限（来自规则数据）。"""

        self._require_initialized()
        return self._limit

    def medicine(self) -> tuple[str, int]:
        """生育丹：(编号, 每次消耗)，来自地点功能配置。"""

        self._require_initialized()
        return self._medicine_code, self._medicine_cost

    def ask_seconds(self) -> int:
        """求子请求的有效秒数（来自规则数据）。"""

        self._require_initialized()
        return self._ask_seconds

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("婚配玩法微服务尚未初始化")

    def _is_parent_pair(self, first: str, second: str) -> bool:
        """两位是否正好是数据显式定义的父方/母方。"""

        genders = self._genders
        if genders is None:
            raise RuntimeError("婚配玩法尚未装载性别定义")
        return (first, second) in (
            (genders.father, genders.mother),
            (genders.mother, genders.father),
        )

    def _child_sex(self, rng: random.Random) -> str:
        """新生儿性别：父方/母方两位等概率，不依赖取值列表位次。"""

        genders = self._genders
        if genders is None:
            raise RuntimeError("婚配玩法尚未装载性别定义")
        return genders.mother if rng.random() < 0.5 else genders.father

    async def view(self, game_user_id: str) -> BirthView:
        """生育前的状态：能不能生、为什么不能。"""

        self._require_initialized()
        active = await self._companion.active(game_user_id)
        if active is None:
            return BirthView("", "", False, "无同行道侣", 0, 0, self._limit)
            # 道侣的名字与性别都在它的定义里（ActiveCompanion 只存编号与版本号）。
        mate_code = str(getattr(active, "companion_id", "") or "")
        mate_name = self._companion.definition(mate_code).name if mate_code else ""
        try:
            profile = await self._character.profile(game_user_id)
        except CharacterNotFoundError as exc:
            raise NotCreated() from exc
        snapshot = await self._bloodline.genealogy_snapshot(game_user_id)
        value = (
            dict(snapshot.value)
            if snapshot is not None and isinstance(snapshot.value, Mapping)
            else {}
        )
        generation = int(value.get("代次") or 0)
        used = int(value.get("胎次") or 0)
        can, reason = await self._check(game_user_id, profile.gender, active)
        return BirthView(
            companion_code=mate_code,
            companion_name=mate_name,
            can_birth=can,
            reason=reason,
            generation=generation,
            births_this_generation=used,
            births_limit=self._limit,
        )

    async def _own_ready(
        self, game_user_id: str, function: str
    ) -> tuple[object, str]:
        """两条路共用的前置：寿元、胎次、生育丹、地点。"""

        profile = await self._character.profile(game_user_id)
        snapshot = await self._bloodline.genealogy_snapshot(game_user_id)
        value = (
            dict(snapshot.value)
            if snapshot is not None and isinstance(snapshot.value, Mapping)
            else {}
        )
        used = int(value.get("胎次") or 0)
        if bool(getattr(profile, "lifespan_full", False)):
            return profile, "自己寿元将尽"
        if used >= self._limit:
            return profile, "胎数已满"
        if self._medicine_code:
            stacks = await self._asset.inventory_stacks(
                game_user_id, self._medicine_code
            )
            total = sum(int(getattr(stack, "quantity", 0) or 0) for stack in stacks)
            if total < max(1, self._medicine_cost):
                return profile, "缺少生育丹"
        if function:
            functions = await self._functions_at(game_user_id)
            if function not in functions:
                return profile, "地点限制"
        return profile, ""

    async def _functions_at(self, game_user_id: str) -> tuple[str, ...]:
        """目标玩家所在地点开放的正式功能；洞天/非地表不供应。"""

        current = await self._location.current(game_user_id)
        if current.space_type != "地表":
            return ()
        return tuple(
            self._world.locate(LocationQuery(xy=current.xy)).available_functions
        )

    async def _check(
        self, game_user_id: str, gender: str, active: object
    ) -> tuple[bool, str]:
        """规则里的六条条件，逐条落实（道侣那一路）。"""

        # 寿元、胎次、生育丹、地点：与求子共用同一段前置。
        _, reason = await self._own_ready(game_user_id, BIRTH_FUNCTION)
        if reason:
            return False, reason
            # 道侣的性别要从它的定义里取：ActiveCompanion 只存道侣编号与版本号。
        mate_id = str(getattr(active, "companion_id", "") or "")
        if mate_id and gender:
            mate_gender = str(self._companion.definition(mate_id).gender or "")
            if mate_gender and not self._is_parent_pair(gender, mate_gender):
                return False, "性别限制"
                # 道侣寿元将尽：血脉失效，也不能再生养（补救的路是夺元重置）。
        if mate_id and await self._companion.lifespan_full(game_user_id, mate_id):
            return False, "道侣寿元将尽"
        return True, ""

    async def _nearby_player(self, game_user_id: str, wanted: str) -> object | None:
        """附近可见玩家里按名字或编号找一位；本地修士不是求子目标，不参与。"""

        candidates = await self._location.nearby_players(game_user_id)
        ids = tuple(value.game_user_id for value in candidates.values)
        if not ids:
            return None
        profiles, states = await asyncio.gather(
            self._character.public_profiles(ids),
            self._player_state.public_many(ids),
        )
        state_by_user = {state.game_user_id: state for state in states}
        for profile in profiles:
            state = state_by_user.get(profile.game_user_id)
            if state is None or not state.appears_nearby:
                continue
            if wanted in (profile.name, profile.game_user_id):
                return profile
        return None

    @replay_after_race()
    async def ask(self, game_user_id: str, target_query: str, request_id: str) -> BirthAsk:
        """向附近一位异性玩家发出求子请求（异步：等对方回应）。"""

        self._require_initialized()
        identifier = strict_text(request_id, "求子发起请求编号", error=HunpeiError)
        committed = await self._database.committed_transaction(game_user_id, identifier)
        if committed is not None:
            if committed.receipt.business_type != "发起求子" or committed.payload["请求目标"] != target_query.strip():
                raise BirthRequestConflict()
            return BirthAsk(**committed.payload["求子结果"])
        existing = self._requests.find(identifier)
        if existing is not None:
            if existing.asker_id != game_user_id or target_query.strip() not in (existing.target_game_user_id, existing.target_name):
                raise BirthRequestConflict()
            return BirthAsk(existing.request_id, existing.target_game_user_id, existing.target_name, existing.expires_at)
        guards = await self._require_action(game_user_id)
        genealogy, genealogy_value = await self._bloodline.genealogy_state(game_user_id)
        from dataclasses import replace
        genealogy_guard = replace(self._bloodline.genealogy_mutation(
            game_user_id, genealogy_value, genealogy.version if genealogy else 0),
            value=genealogy.value if genealogy else None, check_only=True)
        profile, reason = await self._own_ready(game_user_id, ASK_FUNCTION)
        if reason:
            raise BirthDeniedError(reason=reason, limit=self._limit)
        wanted = str(target_query or "").strip()
        if not wanted:
            raise MissingTarget()
        person = await self._nearby_player(game_user_id, wanted)
        if person is None:
            raise TargetAway()
        target_game_user_id = str(getattr(person, "game_user_id", "") or "")
        target_name = str(getattr(person, "name", "") or "")
        if not target_game_user_id:
            raise TargetAway()
        if target_game_user_id == game_user_id:
            raise CannotChooseSelf()
        guards += await self._require_action(target_game_user_id)
        target_profile = await self._character.profile(target_game_user_id)
        target_name = target_profile.name
        if target_profile.lifespan_full:
            raise BirthDeniedError(reason="对方寿元将尽")
        if ASK_FUNCTION not in await self._functions_at(target_game_user_id):
            raise BirthDeniedError(reason="对方地点限制")
        target_gender = target_profile.gender
        own_gender = str(getattr(profile, "gender", "") or "")
        if not self._is_parent_pair(own_gender, target_gender):
            raise BirthDeniedError(reason="性别限制")
        outgoing = await self._database.get(StateAddress(game_user_id, PENDING_STATE, "main"))
        if self._requests.open_from(game_user_id) is not None:
            raise ExistingRequest()
        request_id = identifier
        row, operation = self._requests.prepare(
            request_id=request_id,
            asker_id=game_user_id,
            asker_name=str(getattr(profile, "name", "") or ""),
            target_game_user_id=target_game_user_id,
            target_name=target_name,
            seconds=self._ask_seconds,
        )
        result = BirthAsk(row.request_id, row.target_game_user_id, row.target_name, row.expires_at)
        locations = []
        for user in (game_user_id, target_game_user_id):
            current = await self._location.current(user)
            if current.space_type != "地表" or ASK_FUNCTION not in self._world.locate(LocationQuery(xy=current.xy)).available_functions:
                raise BirthDeniedError(reason="双方地点限制")
            locations.append(LocationMutation(user, current.xy, current.version, current.space_type, current.space_id, check_only=True))
        try:
            await self._database.commit(TransactionCommand(game_user_id, identifier, "发起求子", (
                *guards, *locations, genealogy_guard, operation,
                StateMutation(game_user_id, PENDING_STATE, "main", {"请求编号": identifier}, outgoing.version if outgoing else 0),
            ), {"请求目标": target_query.strip(), "求子结果": asdict(result)}))
        except (StateConflictError, IdempotencyConflictError) as exc:
            raise BirthStateChanged() from exc
        return result

    async def pending(self, game_user_id: str) -> tuple[BirthRequestView, ...]:
        """别人发给我的、还没回应的求子请求。"""

        self._require_initialized()
        await self._require_action(game_user_id, "已创建")
        rows = self._requests.open_for(game_user_id)
        return tuple(
            BirthRequestView(
                request_id=row.request_id,
                asker_id=row.asker_id,
                asker_name=row.asker_name,
                created_at=row.created_at,
                expires_at=row.expires_at,
            )
            for row in rows
        )

    async def _require_action(self, game_user_id: str, rule: str = "自主空闲或休息且可行动") -> tuple:
        try:
            return await self._player_state.plan_guard(game_user_id, rule)
        except PlayerStateError as exc:
            raise BirthDeniedError(reason="状态限制") from exc

    async def respond(self, game_user_id: str, request_query: str, agree: bool) -> BirthRespond:
        """拒绝只要求已创建；同意认领后交割，失败恢复待回应。"""
        self._require_initialized()
        await self._require_action(game_user_id, "已创建")
        wanted = str(request_query or "").strip()
        row = self._requests.find(wanted) if wanted else self._requests.latest_open_for(game_user_id)
        if row is None:
            raise NoRequest()
        if row.target_game_user_id != game_user_id:
            raise RequestOwner()
        committed = await self._database.committed_transaction(row.asker_id, "求子:" + row.request_id)
        if committed is not None:
            if committed.receipt.business_type != "婚配求子":
                raise BirthRequestConflict()
            if committed.payload.get("道侣编号") != game_user_id or committed.payload.get("求子请求") != row.request_id:
                raise BirthRequestConflict()
            result = self._birth_result(committed.payload, replayed=True)
            self._requests.finish(row.request_id, result.newborn.code)
            raise RequestHandled()
        if row.expires_at <= self._now():
            raise RequestExpired()
        if row.status not in (PENDING, PROCESSING):
            raise RequestHandled()
        if not agree:
            if not self._requests.mark(row.request_id, REFUSED):
                raise RequestProcessing()
            return BirthRespond(row.request_id, row.asker_id, row.asker_name, False, None)
        token = self._requests.claim(row.request_id)
        if token is None:
            raise RequestProcessing()
        try:
            result = await self._deliver(row.asker_id, game_user_id, row.request_id, token)
        except BaseException:
            committed = await self._database.committed_transaction(row.asker_id, "求子:" + row.request_id)
            if committed is not None and committed.receipt.business_type == "婚配求子":
                result = self._birth_result(committed.payload, replayed=True)
                self._requests.finish(row.request_id, result.newborn.code)
            else:
                self._requests.release(row.request_id, token)
            raise
        self._requests.finish(row.request_id, result.newborn.code)
        return BirthRespond(row.request_id, row.asker_id, row.asker_name, True, result)

    async def _deliver(self, asker_id: str, target_game_user_id: str, request_id: str, token: str) -> BirthResult:
        """双方准入及身份版本与求方扣丹、胎次、族谱一次交割。"""
        identifier = "求子:" + request_id
        try:
            guards = (*await self._require_action(asker_id), *await self._require_action(target_game_user_id))
            snapshot, value = await self._bloodline.genealogy_state(asker_id)
            profile = await self._character.profile(asker_id)
            target_profile = await self._character.profile(target_game_user_id)
            if profile.lifespan_full or target_profile.lifespan_full:
                raise BirthDeniedError(reason="双方寿元限制")
            if value["胎次"] >= self._limit:
                raise BirthDeniedError(reason="胎数已满", limit=self._limit)
            if not self._is_parent_pair(profile.gender, target_profile.gender):
                raise BirthDeniedError(reason="性别限制")
            locations = []
            for person in (asker_id, target_game_user_id):
                current = await self._location.current(person)
                if current.space_type != "地表" or ASK_FUNCTION not in self._world.locate(LocationQuery(xy=current.xy)).available_functions:
                    raise BirthDeniedError(reason="双方地点限制")
                locations.append(LocationMutation(person, current.xy, current.version, current.space_type, current.space_id, check_only=True))
            own_guard = await self._bloodline.dna_guard(asker_id, profile.gender)
            other_guard = await self._bloodline.dna_guard(target_game_user_id, target_profile.gender)
            if profile.gender == self._genders.father:
                father, mother, race = own_guard, other_guard, target_profile.race
                father_id, mother_id = asker_id, target_game_user_id
            elif profile.gender == self._genders.mother:
                father, mother, race = other_guard, own_guard, profile.race
                father_id, mother_id = target_game_user_id, asker_id
            else:
                raise BirthDeniedError(reason="性别限制")
            rng = random.Random(f"求子:{asker_id}:{request_id}")
            sex = self._child_sex(rng)
            child_dna = self._bloodline.breed(father.value["DNA"], mother.value["DNA"], sex, rng)
            codes = {entry["编号"] for entry in value["族谱"]}
            start = rng.randrange(99999)
            code = next((str(900001 + (start + offset) % 99999) for offset in range(99999)
                         if str(900001 + (start + offset) % 99999) not in codes), None)
            if code is None:
                raise GenealogyFull()
            newborn = Newborn(code, "", sex, race, child_dna, self._bloodline.bloodlines(child_dna), value["代次"])
            value["族谱"].append({"编号": code, "族谱名": "", "玩家名": "", "性别": sex,
                "种族": race, "代次": value["代次"], "父编号": father_id, "母编号": mother_id,
                "DNA": child_dna, "已传位": False})
            value["胎次"] += 1
            inventory = await self._asset.plan_inventory_changes(asker_id, (
                InventoryAdjustment(self._medicine_code, "", -self._medicine_cost),))
            payload = {"新生儿": asdict(newborn), "道侣编号": target_game_user_id,
                "道侣名称": target_profile.name, "代次": value["代次"], "胎次": value["胎次"],
                "胎数上限": self._limit, "丹药编号": self._medicine_code,
                "丹药名称": self._data.entity("丹药", self._medicine_code)["名称"], "求子请求": request_id}
            try:
                claim_guard = self._requests.claim_guard(request_id, token)
            except ValueError as exc:
                raise RequestProcessing() from exc
            receipt = await self._database.commit(TransactionCommand(asker_id, identifier, "婚配求子", (
                self._bloodline.genealogy_mutation(asker_id, value, snapshot.version if snapshot else 0),
                *inventory.operations, *guards, own_guard, other_guard, *locations, claim_guard), payload))
        except (InventoryChangeError, StateConflictError, IdempotencyConflictError, LocationError, JsonDataError) as exc:
            raise _operation_error(exc) from exc
        if receipt.replayed:
            stored = await self._database.committed_transaction(asker_id, identifier)
            if stored is None or stored.receipt.business_type != "婚配求子":
                raise HunpeiError("求子回执缺失")
            payload = stored.payload
        return self._birth_result(payload, replayed=receipt.replayed)

    async def birth(self, game_user_id: str, request_id: str) -> BirthResult:
        """同一快照校验和交割；原请求先回放，不重掷或重复扣丹。"""
        self._require_initialized()
        identifier = strict_text(request_id, "生育请求编号", error=HunpeiError)
        committed = await self._database.committed_transaction(game_user_id, identifier)
        if committed is not None:
            if committed.receipt.business_type != "婚配生育":
                raise BirthRequestConflict()
            return self._birth_result(committed.payload, replayed=True)
        try:
            guards = await self._player_state.plan_guard(game_user_id, "自主空闲或休息且可行动")
            snapshot, value = await self._bloodline.genealogy_state(game_user_id)
            current = await self._location.current(game_user_id)
            location = self._world.locate(LocationQuery(xy=current.xy))
            if current.space_type != "地表" or BIRTH_FUNCTION not in location.available_functions:
                raise BirthDeniedError(reason="地点限制")
            active = await self._companion.active_instance(game_user_id)
            relation = await self._database.get(StateAddress(
                game_user_id, "companion_relation", active.instance.companion_id))
            if relation is None:
                raise HunpeiError("同行道侣缺少关系事实")
            instance_snapshot = await self._database.get(StateAddress(
                game_user_id, "companion_instance", active.instance.companion_id))
            if instance_snapshot is None:
                raise HunpeiError("同行道侣缺少实例事实")
            instance_guard = StateMutation(game_user_id, "companion_instance", active.instance.companion_id,
                                           instance_snapshot.value, instance_snapshot.version)
            state = await self.view(game_user_id)
            if not state.can_birth:
                raise BirthDeniedError(reason=state.reason, limit=self._limit)
            if state.companion_code != active.instance.companion_id:
                raise BirthStateChanged()
            own_profile = await self._character.profile(game_user_id)
            own_guard = await self._bloodline.dna_guard(game_user_id, own_profile.gender)
            definition = self._companion.definition(active.instance.companion_id)
            mate_dna, mate_operation = await self._bloodline.companion_dna_mutation(
                definition.companion_id, definition.gender)
            if mate_operation is None:
                mate_snapshot = await self._database.get(StateAddress(definition.companion_id, "companion_dna", "main"))
                if mate_snapshot is None or mate_snapshot.value != {"DNA": mate_dna}:
                    raise BirthStateChanged()
                mate_operation = StateMutation(definition.companion_id, "companion_dna", "main", mate_snapshot.value, mate_snapshot.version)
            own_dna = own_guard.value["DNA"]
            if not self._is_parent_pair(own_profile.gender, definition.gender):
                raise BirthDeniedError(reason="性别限制")
            if own_profile.gender == self._genders.father:
                father_dna, mother_dna = own_dna, mate_dna
                father_id, mother_id = game_user_id, definition.companion_id
                race = definition.race
            elif own_profile.gender == self._genders.mother:
                father_dna, mother_dna = mate_dna, own_dna
                father_id, mother_id = definition.companion_id, game_user_id
                race = own_profile.race
            else:
                raise BirthDeniedError(reason="性别限制")
            rng = random.Random(f"生育:{game_user_id}:{identifier}")
            sex = self._child_sex(rng)
            child_dna = self._bloodline.breed(father_dna, mother_dna, sex, rng)
            codes = {row["编号"] for row in value["族谱"]}
            start = rng.randrange(99999)
            code = next((str(900001 + (start + offset) % 99999)
                         for offset in range(99999)
                         if str(900001 + (start + offset) % 99999) not in codes), None)
            if code is None:
                raise GenealogyFull()
            newborn = Newborn(code, "", sex, race, child_dna,
                              self._bloodline.bloodlines(child_dna), value["代次"])
            value["族谱"].append({"编号": code, "族谱名": "", "玩家名": "", "性别": sex,
                "种族": race, "代次": value["代次"], "父编号": father_id,
                "母编号": mother_id, "DNA": child_dna, "已传位": False})
            value["胎次"] += 1
            inventory = await self._asset.plan_inventory_changes(game_user_id, (
                InventoryAdjustment(self._medicine_code, "", -self._medicine_cost),))
            active_guard = StateMutation(game_user_id, "companion_active", "main",
                {"道侣编号": active.instance.companion_id}, active.active.version)
            relation_guard = StateMutation(game_user_id, "companion_relation", definition.companion_id,
                                            relation.value, relation.version)
            payload = {"新生儿": asdict(newborn), "道侣编号": definition.companion_id,
                "道侣名称": definition.name, "代次": value["代次"], "胎次": value["胎次"],
                "胎数上限": self._limit, "丹药编号": self._medicine_code,
                "丹药名称": self._data.entity("丹药", self._medicine_code)["名称"]}
            operations = (self._bloodline.genealogy_mutation(game_user_id, value,
                snapshot.version if snapshot is not None else 0), *inventory.operations,
                *guards, own_guard, active_guard, relation_guard, instance_guard,
                LocationMutation(game_user_id, current.xy, current.version, current.space_type, current.space_id, check_only=True))
            if mate_operation is not None:
                operations += (mate_operation,)
            receipt = await self._database.commit(TransactionCommand(
                game_user_id, identifier, "婚配生育", operations, payload))
        except (InventoryChangeError, StateConflictError, IdempotencyConflictError, PlayerStateError,
                CompanionStateError, CompanionCultivationError, JsonDataError) as exc:
            raise _operation_error(exc) from exc
        if receipt.replayed:
            stored = await self._database.committed_transaction(game_user_id, identifier)
            if stored is None or stored.receipt.business_type != "婚配生育":
                raise HunpeiError("生育回执缺失")
            payload = stored.payload
        return self._birth_result(payload, replayed=receipt.replayed)

    @staticmethod
    def _birth_result(payload: Mapping[str, object], *, replayed: bool) -> BirthResult:
        fields = {"新生儿", "道侣编号", "道侣名称", "代次", "胎次", "胎数上限", "丹药编号", "丹药名称"}
        if not fields.issubset(payload):
            raise HunpeiError("生育回执字段不完整")
        raw = payload["新生儿"]
        if not isinstance(raw, Mapping) or set(raw) != {
            "code", "name", "sex", "race", "dna", "bloodlines", "generation"
        }:
            raise HunpeiError("新生儿回执字段不完整")
        newborn = Newborn(raw["code"], raw["name"], raw["sex"], raw["race"], raw["dna"],
                          tuple(raw["bloodlines"]), raw["generation"])
        return BirthResult(newborn, payload["道侣编号"], payload["道侣名称"], payload["代次"],
                           payload["胎次"], payload["胎数上限"], payload["丹药编号"], payload["丹药名称"], replayed)

    async def companion_dna(self, companion_code: str) -> str:
        """道侣的 DNA：另存一份状态，首次固定。"""

        if not companion_code:
            return "000000000000"
            # 道侣的性别是实体定义，不是随机数；DNA 的 G6 必须服从实例性别。
        gender = self._companion.definition(companion_code).gender
        dna, mutation = await self._bloodline.companion_dna_mutation(
            companion_code, gender
        )
        if mutation is not None:
            await self._database.commit(
                TransactionCommand(
                    game_user_id=companion_code,
                    request_id="定道侣DNA:%s" % companion_code,
                    business_type="血脉定道侣DNA",
                    operations=(mutation,),
                    payload={"DNA": dna},
                )
            )
        return dna

    @staticmethod
    def _now() -> float:
        return time.time()
