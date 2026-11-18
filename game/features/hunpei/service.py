"""生育：道侣生育与玩家求子，共用一次事务结算。

两条路的分工见 文档/设计/基础玩法规则.md「生育与求子」：
- 道侣生育：玩家 ↔ NPC 道侣，对象就是当前同行道侣；
- 求子：玩家 ↔ 玩家，一男一女、双方同意（异步请求），孩子归求方、被求者不留记录。

求子请求本身住在非资产日志库（见 store.py）：它只活很短一段时间，过期即失效，
不进玩家存档、不占角色服务的写入权。
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict

from game.core.asset import AssetService, InventoryAdjustment, InventoryChangeError
from game.core.bloodline import BloodlineService
from game.core.character import CharacterNotFoundError, CharacterService
from game.core.companion import CompanionService, CompanionStateError, CompanionCultivationError
from game.core.data import JsonDataService, JsonDataError, strict_text
from game.core.database import (
    DatabaseService,
    StateAddress,
    StateMutation,
    LocationMutation,
    StateConflictError,
    IdempotencyConflictError,
    TransactionCommand,
    runtime_log_database_path,
)
from game.core.location import LocationService
from game.core.player_state import PlayerStateService, PlayerStateError
from game.core.world import LocationQuery, WorldService

from .contracts import (
    BirthAsk,
    BirthDeniedError,
    BirthRequestView,
    BirthRespond,
    BirthResult,
    BirthView,
    HunpeiCopy,
    HunpeiError,
    Newborn,
)
from .presentation import load_hunpei_presentation
from .store import PENDING, PROCESSING, REFUSED, BirthRequestStore

#: 每个道侣的 DNA 另存一份状态（首次需要时固定，不动既有道侣实例契约）。


#: 每代胎数上限的默认值（数据未登记时用）。
DEFAULT_BIRTH_LIMIT = 10

#: 求子请求的默认有效期（数据未登记时用）。
DEFAULT_ASK_SECONDS = 600

#: 生育/求子各自的地点功能名；两者都在妇产科医院。
BIRTH_FUNCTION = "生育"
ASK_FUNCTION = "求子"
LOCATION_LABEL = "妇产科医院"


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
        self._limit = DEFAULT_BIRTH_LIMIT
        self._ask_seconds = DEFAULT_ASK_SECONDS
        self._medicine_code = ""
        self._medicine_cost = 0
        self._copy: HunpeiCopy | None = None
        self._buttons: tuple[Mapping[str, str], ...] = ()
        self._random = random.SystemRandom()

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("婚配玩法微服务已经初始化")
        for ready, label in (
            (self._character.status().initialized, "角色核心"),
            (self._companion.status().initialized, "道侣核心"),
            (self._database.status().initialized, "数据库核心"),
            (self._world.status().initialized, "世界核心"),
        ):
            if not ready:
                raise RuntimeError(f"{label }必须先于婚配玩法启动")
        rule_block = self._data.dataset("婚配规则")
        body = rule_block.get("婚配")
        if not isinstance(body, Mapping):
            raise RuntimeError("婚配规则数据集缺少「婚配」块")
        self._copy, self._buttons = load_hunpei_presentation(
            self._data.dataset("婚配展示")
        )
        self._limit = int(body.get("每代胎数上限") or DEFAULT_BIRTH_LIMIT)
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
        if isinstance(ask, Mapping):
            self._ask_seconds = int(ask.get("有效秒数") or DEFAULT_ASK_SECONDS)
        self._requests.initialize()
        self._initialized = True

    def copy(self) -> HunpeiCopy:
        """展示契约（文本与图标）。"""

        self._require_initialized()
        if self._copy is None:
            raise RuntimeError("婚配展示契约尚未完成初始化")
        return self._copy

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

    async def view(self, game_user_id: str) -> BirthView:
        """生育前的状态：能不能生、为什么不能。"""

        self._require_initialized()
        active = await self._companion.active(game_user_id)
        if active is None:
            return BirthView("", "", False, "没有同行道侣", 0, 0, self._limit)
            # 道侣的名字与性别都在它的定义里（ActiveCompanion 只存编号与版本号）。
        mate_code = str(getattr(active, "companion_id", "") or "")
        mate_name = self._companion.definition(mate_code).name if mate_code else ""
        try:
            profile = await self._character.profile(game_user_id)
        except CharacterNotFoundError as exc:
            raise HunpeiError("尚未创建人物") from exc
        snapshot = await self._bloodline.genealogy_snapshot(game_user_id)
        value = (
            dict(snapshot.value)
            if snapshot is not None and isinstance(snapshot.value, Mapping)
            else {}
        )
        generation = int(value.get("代次") or 0)
        used = int(value.get("胎次") or 0)
        can, reason = await self._check(game_user_id, profile.gender, active, used)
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
    ) -> tuple[object, dict, int, int, str]:
        """两条路共用的前置：寿元、胎次、生育丹、地点。返回 (档案, 状态值, 代次, 胎次, 拒绝原因)。"""

        profile = await self._character.profile(game_user_id)
        snapshot = await self._bloodline.genealogy_snapshot(game_user_id)
        value = (
            dict(snapshot.value)
            if snapshot is not None and isinstance(snapshot.value, Mapping)
            else {}
        )
        generation = int(value.get("代次") or 0)
        used = int(value.get("胎次") or 0)
        if bool(getattr(profile, "lifespan_full", False)):
            return profile, value, generation, used, "你寿元将尽，须先传位"
        if used >= self._limit:
            return (
                profile,
                value,
                generation,
                used,
                "本代胎数已满（%d 胎）" % self._limit,
            )
        if self._medicine_code:
            stacks = await self._asset.inventory_stacks(
                game_user_id, self._medicine_code
            )
            total = sum(int(getattr(stack, "quantity", 0) or 0) for stack in stacks)
            if total < max(1, self._medicine_cost):
                return profile, value, generation, used, "没有生育丹"
        if function:
            functions = await self._functions_at(game_user_id)
            if function not in functions:
                return profile, value, generation, used, "须在%s" % LOCATION_LABEL
        return profile, value, generation, used, ""

    async def _functions_at(self, game_user_id: str) -> tuple[str, ...]:
        """目标玩家所在地点开放的正式功能；洞天/非地表不供应。"""

        current = await self._location.current(game_user_id)
        if current.space_type != "地表":
            return ()
        return tuple(
            self._world.locate(LocationQuery(xy=current.xy)).available_functions
        )

    async def _hospital_ready(self, game_user_id: str) -> str:
        """求子的另一方：只需要站在妇产科医院；生育丹由求方出。"""

        functions = await self._functions_at(game_user_id)
        if ASK_FUNCTION not in functions:
            return "须在%s" % LOCATION_LABEL
        return ""

    async def _check(
        self, game_user_id: str, gender: str, active: object, used: int
    ) -> tuple[bool, str]:
        """规则里的六条条件，逐条落实（道侣那一路）。"""

        # 寿元、胎次、生育丹、地点：与求子共用同一段前置。
        _, _, _, _, reason = await self._own_ready(game_user_id, BIRTH_FUNCTION)
        if reason:
            return False, reason
            # 道侣的性别要从它的定义里取：ActiveCompanion 只存道侣编号与版本号。
        mate_id = str(getattr(active, "companion_id", "") or "")
        if mate_id and gender:
            mate_gender = str(self._companion.definition(mate_id).gender or "")
            if mate_gender and gender == mate_gender:
                return False, "双方并非异性"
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

    async def ask(self, game_user_id: str, target_query: str, request_id: str) -> BirthAsk:
        """向附近一位异性玩家发出求子请求（异步：等对方回应）。"""

        self._require_initialized()
        identifier = strict_text(request_id, "求子发起请求编号", error=HunpeiError)
        existing = self._requests.find(identifier)
        if existing is not None:
            if existing.asker_id != game_user_id or target_query.strip() not in (existing.target_game_user_id, existing.target_name):
                raise HunpeiError("请求编号已经用于其他求子意图")
            return BirthAsk(existing.request_id, existing.target_game_user_id, existing.target_name, existing.expires_at)
        await self._require_action(game_user_id)
        profile, _, _, _, reason = await self._own_ready(game_user_id, ASK_FUNCTION)
        if reason:
            raise BirthDeniedError(reason)
        wanted = str(target_query or "").strip()
        if not wanted:
            raise HunpeiError("求子要写对方的名字")
        person = await self._nearby_player(game_user_id, wanted)
        if person is None:
            raise HunpeiError("附近没有这位修士")
        target_game_user_id = str(getattr(person, "game_user_id", "") or "")
        target_name = str(getattr(person, "name", "") or "")
        if not target_game_user_id:
            raise HunpeiError("附近没有这位修士")
        if target_game_user_id == game_user_id:
            raise HunpeiError("不能向自己求子")
        await self._require_action(target_game_user_id)
        if (await self._character.profile(target_game_user_id)).lifespan_full:
            raise BirthDeniedError("对方寿元将尽")
        target_reason = await self._hospital_ready(target_game_user_id)
        if target_reason:
            raise BirthDeniedError("对方现在不能求子：%s" % target_reason)
        target_gender = str(getattr(person, "gender", "") or "")
        own_gender = str(getattr(profile, "gender", "") or "")
        if not own_gender or not target_gender or own_gender == target_gender:
            raise BirthDeniedError("求子必须一男一女")
        if self._requests.open_from(game_user_id) is not None:
            raise HunpeiError("你已有一条求子请求还没被回应")
        request_id = identifier
        row = self._create_request(
            request_id=request_id,
            asker_id=game_user_id,
            asker_name=str(getattr(profile, "name", "") or ""),
            target_game_user_id=target_game_user_id,
            target_name=target_name,
            seconds=self._ask_seconds,
        )
        return BirthAsk(
            request_id=row.request_id,
            target_game_user_id=row.target_game_user_id,
            target_name=row.target_name,
            expires_at=row.expires_at,
        )

    def _create_request(self, **values):
        try:
            return self._requests.create(**values)
        except ValueError as exc:
            raise HunpeiError(str(exc)) from exc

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
            raise BirthDeniedError(str(exc)) from exc

    async def respond(self, game_user_id: str, request_query: str, agree: bool) -> BirthRespond:
        """拒绝只要求已创建；同意认领后交割，失败恢复待回应。"""
        self._require_initialized()
        await self._require_action(game_user_id, "已创建")
        wanted = str(request_query or "").strip()
        row = self._requests.find(wanted) if wanted else self._requests.latest_open_for(game_user_id)
        if row is None:
            raise HunpeiError("没有待处理的求子请求")
        if row.target_game_user_id != game_user_id:
            raise HunpeiError("这条求子请求不是发给你的")
        committed = await self._database.committed_transaction(row.asker_id, "求子:" + row.request_id)
        if committed is not None:
            if committed.receipt.business_type != "婚配求子":
                raise HunpeiError("请求编号已经用于其他操作")
            if committed.payload.get("道侣编号") != game_user_id or committed.payload.get("求子请求") != row.request_id:
                raise HunpeiError("求子请求与已提交结果不一致")
            result = self._birth_result(committed.payload, replayed=True)
            self._requests.finish(row.request_id, result.newborn.code)
            raise HunpeiError("这份求子请求已经处理过")
        if row.expires_at <= self._now():
            raise HunpeiError("这份求子请求已经过期")
        if row.status not in (PENDING, PROCESSING):
            raise HunpeiError("这份求子请求已经处理过")
        if not agree:
            if not self._requests.mark(row.request_id, REFUSED):
                raise HunpeiError("这份求子请求正在处理或已经处理过")
            return BirthRespond(row.request_id, row.asker_id, row.asker_name, False, None)
        token = self._requests.claim(row.request_id)
        if token is None:
            raise HunpeiError("这份求子请求正在处理或已经处理过")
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
                raise BirthDeniedError("双方须寿元未尽")
            if value["胎次"] >= self._limit:
                raise BirthDeniedError("本代胎数已满")
            if profile.gender == target_profile.gender:
                raise BirthDeniedError("求子必须一男一女")
            locations = []
            for person in (asker_id, target_game_user_id):
                current = await self._location.current(person)
                if current.space_type != "地表" or ASK_FUNCTION not in self._world.locate(LocationQuery(xy=current.xy)).available_functions:
                    raise BirthDeniedError("双方须在妇产科医院")
                locations.append(LocationMutation(person, current.xy, current.version, current.space_type, current.space_id))
            own_guard = await self._bloodline.dna_guard(asker_id, profile.gender)
            other_guard = await self._bloodline.dna_guard(target_game_user_id, target_profile.gender)
            if profile.gender == "男":
                father, mother, race = own_guard, other_guard, target_profile.race
                father_id, mother_id = asker_id, target_game_user_id
            else:
                father, mother, race = other_guard, own_guard, profile.race
                father_id, mother_id = target_game_user_id, asker_id
            rng = random.Random(f"求子:{asker_id}:{request_id}")
            sex = "女" if rng.random() < 0.5 else "男"
            child_dna = self._bloodline.breed(father.value["DNA"], mother.value["DNA"], sex, rng)
            codes = {entry["编号"] for entry in value["族谱"]}
            start = rng.randrange(99999)
            code = next((str(900001 + (start + offset) % 99999) for offset in range(99999)
                         if str(900001 + (start + offset) % 99999) not in codes), None)
            if code is None:
                raise HunpeiError("族谱编号空间已满")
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
            if not self._requests.owns_claim(request_id, token):
                raise HunpeiError("求子执行认领已经失效，请重试")
            receipt = await self._database.commit(TransactionCommand(asker_id, identifier, "婚配求子", (
                self._bloodline.genealogy_mutation(asker_id, value, snapshot.version if snapshot else 0),
                *inventory.operations, *guards, own_guard, other_guard, *locations), payload))
        except (InventoryChangeError, StateConflictError, IdempotencyConflictError, JsonDataError) as exc:
            raise HunpeiError(str(exc)) from exc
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
                raise HunpeiError("请求编号已经用于其他操作")
            return self._birth_result(committed.payload, replayed=True)
        try:
            guards = await self._player_state.plan_guard(game_user_id, "自主空闲或休息且可行动")
            snapshot, value = await self._bloodline.genealogy_state(game_user_id)
            current = await self._location.current(game_user_id)
            location = self._world.locate(LocationQuery(xy=current.xy))
            if current.space_type != "地表" or BIRTH_FUNCTION not in location.available_functions:
                raise BirthDeniedError("须在妇产科医院")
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
                raise BirthDeniedError(state.reason)
            if state.companion_code != active.instance.companion_id:
                raise HunpeiError("同行道侣已经变化，请重试")
            own_profile = await self._character.profile(game_user_id)
            own_guard = await self._bloodline.dna_guard(game_user_id, own_profile.gender)
            definition = self._companion.definition(active.instance.companion_id)
            mate_dna, mate_operation = await self._bloodline.companion_dna_mutation(
                definition.companion_id, definition.gender)
            if mate_operation is None:
                mate_snapshot = await self._database.get(StateAddress(definition.companion_id, "companion_dna", "main"))
                if mate_snapshot is None or mate_snapshot.value != {"DNA": mate_dna}:
                    raise HunpeiError("道侣血脉已经变化，请重试")
                mate_operation = StateMutation(definition.companion_id, "companion_dna", "main", mate_snapshot.value, mate_snapshot.version)
            own_dna = own_guard.value["DNA"]
            if own_profile.gender == "男":
                father_dna, mother_dna = own_dna, mate_dna
                father_id, mother_id = game_user_id, definition.companion_id
                race = definition.race
            else:
                father_dna, mother_dna = mate_dna, own_dna
                father_id, mother_id = definition.companion_id, game_user_id
                race = own_profile.race
            rng = random.Random(f"生育:{game_user_id}:{identifier}")
            sex = "女" if rng.random() < 0.5 else "男"
            child_dna = self._bloodline.breed(father_dna, mother_dna, sex, rng)
            codes = {row["编号"] for row in value["族谱"]}
            start = rng.randrange(99999)
            code = next((str(900001 + (start + offset) % 99999)
                         for offset in range(99999)
                         if str(900001 + (start + offset) % 99999) not in codes), None)
            if code is None:
                raise HunpeiError("族谱编号空间已满")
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
                LocationMutation(game_user_id, current.xy, current.version, current.space_type, current.space_id))
            if mate_operation is not None:
                operations += (mate_operation,)
            receipt = await self._database.commit(TransactionCommand(
                game_user_id, identifier, "婚配生育", operations, payload))
        except (InventoryChangeError, StateConflictError, IdempotencyConflictError, PlayerStateError,
                CompanionStateError, CompanionCultivationError, JsonDataError) as exc:
            raise HunpeiError(str(exc)) from exc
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
