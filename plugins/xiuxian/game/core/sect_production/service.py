"""解释宗门资源生产 JSON，并原子结算灵脉与灵田产出。"""

from __future__ import annotations

from plugins.xiuxian.game.core.sect import SectMember, SectService
from plugins.xiuxian.game.core.database import (
    SharedEntityRecord,
    DatabaseService,
    DatabaseMutation,
    IdempotencyConflictError,
    SharedConstraintError,
    SharedEntityMutation,
    StateConflictError,
    TransactionCommand,
    StateAddress,
    StateMutation,
    SharedMemberMutation,
    LocationMutation,
)

import hashlib
import random
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from types import MappingProxyType

from plugins.xiuxian.game.core.activity_shared import utc
from plugins.xiuxian.game.core.asset import AssetEntry, AssetService, AssetStateError
from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    nonempty_text,
    nonnegative_int,
    positive_int,
)
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService, PlayerStateError
from plugins.xiuxian.game.core.pool import PoolService
from plugins.xiuxian.game.core.sect_assets import SectAssetError, SectAssetService
from plugins.xiuxian.game.core.sect_progress import SectProgressService
from plugins.xiuxian.game.core.scaled_quantity import scaled_quantity
from .plan import plan_production_cycles

from .contracts import (
    SectProductionError,
    SectProductionFacility,
    SectProductionOutput,
    SectProductionResult,
    SectProductionStatus,
    SectProductionView,
)

_FACILITY_TYPES = ("灵脉", "灵田")
_ENTITY_TYPES = {"灵脉": "宗门灵脉", "灵田": "宗门灵田"}
_TERRAIN_KEY = "选定地形"
_LEADER_DENIED = "只有宗主可以操作宗门资源"


class SectProductionService:
    """宗门资源设施的唯一生产核心。"""

    def __init__(
        self,
        data: JsonDataService,
        database: DatabaseService,
        sect: SectService,
        assets: SectAssetService,
        asset: AssetService,
        pool: PoolService,
        location: LocationService,
        progress: SectProgressService,
        player_state: PlayerStateService,
    ) -> None:
        self._data = data
        self._database = database
        self._sect = sect
        self._assets = assets
        self._asset = asset
        self._pool = pool
        self._location = location
        self._progress = progress
        self._player_state = player_state
        self._guard_rules: dict[str, str] = {}
        self._initialized = False
        self._facilities: Mapping[str, SectProductionFacility] = MappingProxyType({})
        self._rule_version = ""

    def initialize(self) -> SectProductionStatus:
        if self._initialized:
            raise RuntimeError("宗门资源生产核心已经初始化")
        if not self._data.status().loaded:
            raise RuntimeError("JSON 数据微服务必须先于宗门资源生产核心启动")
        raw = dict(self._data.dataset("产出周期").get("周期"))
        self._rule_version = nonempty_text(raw.get("规则版本"), "产出.规则版本")
        if raw.get("结算") != {"超额轮次": "丢弃", "未满轮进度": "保留", "地形切换": "先结算成熟轮次"}:
            raise JsonDataError("产出结算必须声明六轮储量封顶,余时保留和换地形先结算")
        period = positive_int(raw.get("周期秒"), "产出.周期秒")
        catch_up = positive_int(raw.get("累计轮数上限"), "产出.累计轮数上限")
        multiplier = _positive_float(raw.get("基础产量倍率"), "产出.基础产量倍率")
        rule_sources = {"灵脉": "灵脉规则", "灵田": "灵田规则"}
        outputs: dict[str, object] = {}
        for kind in _FACILITY_TYPES:
            value = require_mapping(
                self._data.dataset(rule_sources[kind]).get(kind),
                f"产出.规则.{kind }",
            )
            if nonempty_text(value.get("名称"), f"产出.规则.{kind }.名称") != kind:
                raise JsonDataError(f"产出设施名称必须为{kind }")
            self._guard_rules[kind] = nonempty_text(value.get("状态守卫"), f"{kind}.状态守卫")
            outputs[kind] = require_mapping(
                value.get("产出"), f"产出.规则.{kind }.产出"
            )
        loaded: dict[str, SectProductionFacility] = {}
        for kind in _FACILITY_TYPES:
            output = require_mapping(outputs.get(kind), f"产出.产出.{kind }")
            primary_key = "灵石范围" if kind == "灵脉" else "灵植数量"
            material_key = "灵矿数量" if kind == "灵脉" else "灵植数量"
            loaded[kind] = SectProductionFacility(
                kind,
                kind,
                period,
                catch_up,
                multiplier,
                _range(output.get(primary_key), f"产出.产出.{kind }.{primary_key }"),
                _range(output.get(material_key), f"产出.产出.{kind }.{material_key }"),
                self._terrain_options(kind, output),
            )
        self._facilities = MappingProxyType(loaded)
        self._validate_outputs(outputs)
        self._initialized = True
        return self.status()

    def status(self) -> SectProductionStatus:
        return SectProductionStatus(self._initialized, tuple(self._facilities.values()))

    async def view(
        self, kind: str, game_user_id: str, *, now: datetime | None = None
    ) -> SectProductionView:
        member, facility = await self._context(kind, game_user_id)
        current = utc(now, naive="assume")
        record = await self._database.get_shared_entity(
            _ENTITY_TYPES[facility.kind], member.sect_id
        )
        return self._view_from_record(facility, member.role, record, current)

    async def collect(
        self, kind: str, game_user_id: str, request_id: str, *,
        now: datetime | None = None, start: bool | None = None,
    ) -> SectProductionResult:
        """开启或收取；显式开启与收取分别记录请求，不以当前状态推断回放。"""
        action = "开启" if start is True else "收取" if start is False else "生产"
        return await self._execute(kind, game_user_id, request_id, action, "", now)

    async def select_terrain(
        self, kind: str, game_user_id: str, request_id: str, terrain: str, *,
        now: datetime | None = None,
    ) -> SectProductionResult:
        chosen = _terrain_choice(self._facility(kind), terrain)
        return await self._execute(kind, game_user_id, request_id, "选地形", chosen, now)

    async def clear_terrain(
        self, kind: str, game_user_id: str, request_id: str, *,
        now: datetime | None = None,
    ) -> SectProductionResult:
        return await self._execute(kind, game_user_id, request_id, "清地形", "", now)

    async def _replay(self, user: str, request: str, spec: dict) -> SectProductionResult | None:
        committed = await self._database.committed_transaction(user, _request(request))
        if committed is None:
            return None
        if committed.receipt.business_type != "宗门资源生产" or committed.payload.get("请求") != spec:
            raise SectProductionError("请求编号已经用于其他操作或生产参数", reason="请求冲突")
        return _result(committed.payload, True)

    async def _execute(
        self, kind: str, user: str, request: str, action: str,
        terrain: str, now: datetime | None,
    ) -> SectProductionResult:
        facility = self._facility(kind)
        kind = facility.kind
        spec = {"设施": facility.kind, "操作": action, "地形": terrain}
        replay = await self._replay(user, request, spec)
        if replay is not None:
            return replay
        try:
            member, guards = await self._production_guards(kind, user)
            current = utc(now, naive="assume")
            entity_type = _ENTITY_TYPES[kind]
            record = await self._database.get_shared_entity(entity_type, member.sect_id)
            newly_started = record is None
            if newly_started and action not in ("开启", "生产"):
                raise SectProductionError(f"{kind}尚未开启,请先发送:{kind} 开启", reason="尚未开启")
            if not newly_started and action == "开启":
                raise SectProductionError(f"{kind}已经开启,无需重复开启", reason="已经开启")
            outputs, stones, cycles = (), 0, 0
            gain = ()
            balance = await self._asset.spirit_stone_balance(user)
            if record is None:
                next_value = _state_value(member.sect_id, kind, current, self._rule_version)
            else:
                value = _production_value(record, facility)
                last = _time(value["上次结算时间"], f"{kind}.上次结算时间")
                sequence = _nonnegative_int(value["结算序号"], f"{kind}.结算序号")
                old_terrain = _selected_terrain(value, facility)
                cycle_plan = plan_production_cycles(
                    last=last,
                    current=current,
                    period_seconds=facility.period_seconds,
                    catch_up_limit=facility.catch_up_limit,
                    sequence=sequence,
                )
                elapsed = cycle_plan.elapsed_cycles
                cycles = cycle_plan.settled_cycles
                if cycles:
                    multiplier = (await self._progress.snapshot(member.sect_id)).production_multiplier
                    # 超过储量上限的轮次不发放；轮次游标仍跨过全部已过去的周期。
                    outputs, stones = self._roll(
                        facility, member.sect_id, sequence + elapsed - cycles,
                        cycles, multiplier, old_terrain,
                    )
                    gain, balance = await self._assets.plan_leader_gain(
                        member.sect_id, stones,
                        tuple(AssetEntry("基础物品", item.category, item.content_id, "",
                                         item.name, item.grade_id, item.grade_name, item.quantity)
                              for item in outputs),
                    )
                settled_at = cycle_plan.settled_at
                next_value = _state_value(
                    member.sect_id, kind, settled_at, self._rule_version,
                    sequence=cycle_plan.sequence_after,
                    terrain=terrain if action in ("选地形", "清地形") else old_terrain,
                )
            view = self._view_from_values(facility, member.role, next_value, current)
            result = SectProductionResult(view, newly_started, cycles, outputs, stones, balance, False)
            payload = {"请求": spec, "宗门编号": member.sect_id, "接收者": user,
                       "结果": _result_payload(result)}
            state_guards = tuple(row for row in guards if isinstance(row, StateMutation))
            others = tuple(row for row in guards if not isinstance(row, StateMutation))
            operations = self._player_state.merge_guard(state_guards, gain)
            receipt = await self._database.commit(TransactionCommand(
                user, _request(request), "宗门资源生产",
                (*operations, *others, SharedEntityMutation(
                    entity_type, member.sect_id, next_value, record.version if record else 0,
                    check_only=record is not None and next_value == record.value,
                )), payload,
            ))
            if receipt.replayed:
                replay = await self._replay(user, request, spec)
                if replay is None:
                    raise SectProductionError("生产回放缺少已提交回执")
                return replay
            return result
        except (StateConflictError, SharedConstraintError, IdempotencyConflictError,
                SectAssetError, AssetStateError, PlayerStateError, SectProductionError) as exc:
            replay = await self._replay(user, request, spec)
            if replay is not None:
                return replay
            if isinstance(exc, SectProductionError):
                raise
            if isinstance(exc, IdempotencyConflictError):
                reason = "请求冲突"
            elif isinstance(exc, (StateConflictError, SharedConstraintError)):
                reason = "状态变化"
            else:
                reason = ""
            raise SectProductionError(str(exc), reason=reason) from exc

    async def _production_guards(
        self, kind: str, user: str,
    ) -> tuple[SectMember, tuple[DatabaseMutation, ...]]:
        """固定准入、宗主、成员集合、位置及生产倍率的贡献来源。"""
        admission = await self._player_state.plan_guard(user, self._guard_rules[kind])
        location = await self._location.current(user)
        member, _ = await self._context(kind, user)
        sect = await self._database.get_shared_entity("宗门", member.sect_id)
        if sect is None:
            raise SectProductionError("宗门已经变化,请重试", reason="状态变化")
        members = await self._sect.members(member.sect_id)
        if member not in members:
            raise SectProductionError("宗门成员已经变化,请重试", reason="状态变化")
        snapshots = await self._database.get_many(tuple(
            StateAddress(row.game_user_id, "character", "main") for row in members
        ))
        if len(snapshots) != len(members):
            raise SectProductionError("宗门成员人物事实不完整")
        own = next(row for row in admission if row.state_type == "character")
        guards = [replace(row, check_only=True) for row in admission]
        for row in snapshots:
            if row.address.game_user_id == user:
                if row.version != own.expected_version or row.value != own.value:
                    raise SectProductionError("人物已经变化,请重试", reason="状态变化")
            else:
                guards.append(StateMutation(row.address.game_user_id, "character", "main",
                                            row.value, row.version, check_only=True))
        guards.append(SharedEntityMutation("宗门", member.sect_id, sect.value, sect.version, check_only=True))
        guards.extend(SharedMemberMutation("宗门", row.game_user_id, row.sect_id, row.role,
                                          row.join_order, row.version, check_only=True) for row in members)
        guards.append(LocationMutation(user, location.xy, location.version,
                                       location.space_type, location.space_id, check_only=True))
        return member, tuple(guards)

    def _facility(self, kind: str) -> SectProductionFacility:
        self._require()
        facility = self._facilities.get(str(kind or "").strip())
        if facility is None:
            raise SectProductionError("未知宗门资源设施")
        return facility

    def _terrain_options(
        self, kind: str, output: Mapping[str, object]
    ) -> tuple[str, ...]:
        """读设施的可选地形，并核到已登记的基础物品池上。

        灵田选 `灵植-<地形>`，灵脉选 `灵矿-<地形>`。声明了却对不上池子、
        或池里混入别的类别，都会给玩家一个抽不出东西的选项——启动期直接报。
        """

        if kind not in ("灵田", "灵脉"):
            raise JsonDataError(f"未知宗门资源设施:{kind }")
        declared = output.get("可选地形")
        options = _require_texts(declared, f"产出.产出.{kind }.可选地形")
        if not options:
            raise JsonDataError(f"宗门{kind }必须声明可选地形")
        if len(set(options)) != len(options):
            raise JsonDataError(f"宗门{kind }的可选地形不能重复")
        prefix = "灵植-" if kind == "灵田" else "灵矿-"
        expected = "灵植" if kind == "灵田" else "灵矿"
        label = "灵植池" if kind == "灵田" else "灵矿池"
        pools = self._data.pools()
        for name in options:
            if not name.startswith(prefix):
                raise JsonDataError(f"宗门{kind }可选地形必须是{label }:{name }")
            if pools.get(name) != "基础物品":
                raise JsonDataError(f"宗门{kind }可选地形不是已登记的{label }:{name }")
            for item_id in self._data.pool_members((name,), "基础物品"):
                record = self._data.entity_record("基础物品", item_id)
                if record.number_category != expected:
                    raise JsonDataError(
                        f"{label }混入了非{expected }:{name }/{item_id }"
                    )
        return options

    async def _context(
        self,
        kind: str,
        game_user_id: str,
    ) -> tuple[SectMember, SectProductionFacility]:
        facility = self._facility(kind)
        try:
            await self._player_state.plan_guard(game_user_id, self._guard_rules[facility.kind])
        except PlayerStateError as exc:
            raise SectProductionError(str(exc), reason="状态限制") from exc
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise SectProductionError("尚未加入宗门", reason="未入宗门")
        if not self._sect.is_leader(member.role):
            raise SectProductionError(_LEADER_DENIED, reason="宗主权限")
        sect = await self._sect.sect(member.sect_id)
        current = await self._location.current(game_user_id)
        if (
            sect is None
            or current.space_type != "芥子空间"
            or current.space_id != sect.space_id
        ):
            raise SectProductionError("只有在本宗园区才能使用资源设施", reason="园区限制")
        return member, facility

    def _roll(
        self,
        facility: SectProductionFacility,
        sect_id: str,
        sequence: int,
        cycles: int,
        multiplier: float = 1.0,
        terrain: str = "",
    ) -> tuple[tuple[SectProductionOutput, ...], int]:
        totals: dict[tuple[str, str, str], int] = {}
        stones = 0
        for offset in range(cycles):
            cycle = sequence + offset
            seed = _seed(self._rule_version, sect_id, facility.kind, cycle)
            rng = random.Random(seed)
            if facility.kind == "灵脉":
                stones += scaled_quantity(
                    rng.randint(*facility.primary_range) * facility.base_multiplier,
                    multiplier,
                    rng,
                )
                category = "灵矿"
                quantity = scaled_quantity(
                    rng.randint(*facility.material_range) * facility.base_multiplier,
                    multiplier,
                    rng,
                )
            else:
                category = "灵植"
                quantity = scaled_quantity(
                    rng.randint(*facility.material_range) * facility.base_multiplier,
                    multiplier,
                    rng,
                )
            item_id = self._draw_item(category, terrain, seed ^ 0xA5A5A5A5)
            grade = self._asset.draw_drop_grade(seed=seed ^ 0x5A5A5A5A)
            key = (category, item_id, grade.grade_id)
            totals[key] = totals.get(key, 0) + quantity
        outputs = tuple(
            SectProductionOutput(
                category,
                content_id,
                _entity_name(self._data, content_id),
                grade_id,
                self._asset.grade(grade_id).name,
                quantity,
            )
            for (category, content_id, grade_id), quantity in sorted(totals.items())
            if quantity > 0
        )
        return outputs, stones

    def _draw_item(self, category: str, terrain: str, seed: int) -> str:
        """选地形从对应池抽取，未选地形从该类别全池抽取。"""

        if terrain:
            return self._pool.draw_pools((terrain,), count=1, seed=seed)[0]
        return self._pool.draw_item_category(category, seed=seed)[0]

    def _view_from_record(
        self,
        facility: SectProductionFacility,
        role: str,
        record: SharedEntityRecord | None,
        current: datetime,
    ) -> SectProductionView:
        if record is None:
            return SectProductionView(
                facility,
                role,
                self._sect.is_leader(role),
                False,
                None,
                0,
                facility.period_seconds,
            )
        return self._view_from_values(facility, role, _production_value(record, facility), current)

    def _view_from_values(
        self,
        facility: SectProductionFacility,
        role: str,
        value: Mapping[str, object],
        current: datetime,
    ) -> SectProductionView:
        last = _time(value["上次结算时间"], f"{facility .kind }.上次结算时间")
        cycle_plan = plan_production_cycles(
            last=last,
            current=current,
            period_seconds=facility.period_seconds,
            catch_up_limit=facility.catch_up_limit,
        )
        pending = cycle_plan.settled_cycles
        remaining = cycle_plan.remaining_seconds
        return SectProductionView(
            facility,
            role,
            self._sect.is_leader(role),
            True,
            last,
            pending,
            remaining,
            _selected_terrain(value, facility),
        )

    def _validate_outputs(self, outputs: Mapping[str, object]) -> None:
        for kind in _FACILITY_TYPES:
            value = require_mapping(outputs.get(kind), f"产出.产出.{kind }")
            if kind == "灵脉" and _require_texts(
                value.get("类别"), f"产出.产出.{kind }.类别"
            ) != ("灵石", "灵矿"):
                raise JsonDataError("灵脉产出必须是灵石和灵矿")
            if kind == "灵田" and _require_texts(
                value.get("类别"), f"产出.产出.{kind }.类别"
            ) != ("灵植",):
                raise JsonDataError("灵田产出必须是灵植")

    def _require(self) -> None:
        if not self._initialized:
            raise RuntimeError("宗门资源生产核心尚未初始化")


def _state_value(
    sect_id: str,
    kind: str,
    settled_at: datetime,
    version: str,
    *,
    sequence: int = 0,
    terrain: str = "",
) -> dict[str, object]:
    value = {
        "名称": f"{kind }-{sect_id }",
        "宗门编号": sect_id,
        "设施": kind,
        "上次结算时间": settled_at.isoformat(),
        "结算序号": sequence,
        "规则版本": version,
    }
    value[_TERRAIN_KEY] = terrain
    return value


def _selected_terrain(
    value: Mapping[str, object], facility: SectProductionFacility
) -> str:
    """生产状态必须保存当前契约中的有效地形，空字符串表示全池。"""
    if _TERRAIN_KEY not in value or not isinstance(value[_TERRAIN_KEY], str):
        raise SectProductionError("生产状态缺少选定地形")
    stored = value[_TERRAIN_KEY]
    if stored and stored not in facility.terrain_options:
        raise SectProductionError("生产状态包含未定义地形")
    return stored



def _terrain_choice(facility: SectProductionFacility, value: str) -> str:
    """把玩家给的地形收成池名，并核到该设施声明的可选地形上。"""

    if not facility.terrain_options:
        raise SectProductionError(f"{facility.kind}不能选定地形", reason="地形不可选")
    name = str(value or "").strip()
    if not name:
        raise SectProductionError(f"{facility.kind}地形不能为空", reason="地形为空")
    prefix = "灵植-" if facility.kind == "灵田" else "灵矿-"
    pool = name if name.startswith(prefix) else f"{prefix }{name }"
    if pool not in facility.terrain_options:
        raise SectProductionError(f"未知{facility.kind}地形:{name}", reason="地形未知")
    return pool


def _seed(version: str, sect_id: str, kind: str, sequence: int) -> int:
    raw = f"{version }|{sect_id }|{kind }|{sequence }".encode()
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def _time(value: object, label: str) -> datetime:
    try:
        result = datetime.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise SectProductionError(f"{label }格式错误") from exc
    return utc(result, naive="assume")


def _require_texts(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise JsonDataError(f"{label }必须是字符串数组")
    return tuple(nonempty_text(item, label) for item in value)


def _nonnegative_int(value: object, label: str) -> int:
    return nonnegative_int(value, label, error=SectProductionError)


def _positive_float(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise JsonDataError(f"{label }必须是正数")
    return float(value)


def _range(value: object, label: str) -> tuple[int, int]:
    if (
        not isinstance(value, Sequence)
        or isinstance(value, (str, bytes))
        or len(value) != 2
        or any(isinstance(item, bool) or not isinstance(item, int) for item in value)
        or value[0] < 1
        or value[1] < value[0]
    ):
        raise JsonDataError(f"{label }必须是正整数范围")
    return int(value[0]), int(value[1])


def _request(value: str) -> str:
    result = str(value or "").strip()
    if not result:
        raise SectProductionError("请求编号不能为空")
    return result


def _entity_name(data: JsonDataService, content_id: str) -> str:
    value = data.entity("基础物品", content_id)
    name = str(value.get("名称") or "").strip()
    if not name:
        raise SectProductionError(f"物品缺少名称:{content_id }")
    return name


def _result_payload(result: SectProductionResult) -> dict:
    value = asdict(result)
    value.pop("replayed")
    value["view"]["last_settled_at"] = result.view.last_settled_at.isoformat() if result.view.last_settled_at else None
    return value


def _result(payload: Mapping[str, object], replayed: bool) -> SectProductionResult:
    """只接受完整当前回执，不以当前规则或玩家状态补造结果。"""
    if set(payload) != {"请求", "宗门编号", "接收者", "结果"}:
        raise SectProductionError("生产回执字段不完整")
    try:
        raw = dict(payload["结果"])
        if set(raw) != {"view", "newly_started", "settled_cycles", "outputs", "spirit_stones", "spirit_stones_after"}:
            raise ValueError("结果字段")
        view = dict(raw.pop("view"))
        facility = dict(view.pop("facility"))
        for key in ("primary_range", "material_range", "terrain_options"):
            facility[key] = tuple(facility[key])
        facility = SectProductionFacility(**facility)
        view["last_settled_at"] = _time(view["last_settled_at"], "回执结算时间") if view["last_settled_at"] is not None else None
        view = SectProductionView(facility=facility, **view)
        outputs = tuple(SectProductionOutput(**row) for row in raw.pop("outputs"))
        if facility.kind != payload["请求"]["设施"] or not payload["宗门编号"] or not payload["接收者"]:
            raise ValueError("回执归属")
        if type(view.can_collect) is not bool or type(view.started) is not bool or not isinstance(view.role, str):
            raise ValueError("查看标记")
        for number in (facility.period_seconds, facility.catch_up_limit, view.next_cycle_seconds):
            positive_int(number, "生产回执数值", error=SectProductionError)
        _nonnegative_int(view.pending_cycles, "生产回执待收轮数")
        if not isinstance(view.terrain, str) or (view.terrain and view.terrain not in facility.terrain_options):
            raise ValueError("回执地形")
        for output in outputs:
            if output.category != ("灵植" if facility.kind == "灵田" else "灵矿"):
                raise ValueError("回执产出类别")
            for text in (output.content_id, output.name, output.grade_id, output.grade_name):
                if not isinstance(text, str) or not text:
                    raise ValueError("产出文本")
            positive_int(output.quantity, "产出数量", error=SectProductionError)
        for key in ("settled_cycles", "spirit_stones", "spirit_stones_after"):
            _nonnegative_int(raw[key], key)
        if type(raw["newly_started"]) is not bool:
            raise ValueError("开启标记")
        return SectProductionResult(view=view, outputs=outputs, replayed=replayed, **raw)
    except (TypeError, KeyError, ValueError) as exc:
        raise SectProductionError("生产回执结果不完整或无效") from exc


def _production_value(record: SharedEntityRecord, facility: SectProductionFacility) -> Mapping[str, object]:
    value = record.value
    if set(value) != {"名称", "宗门编号", "设施", "上次结算时间", "结算序号", "规则版本", "选定地形"}:
        raise SectProductionError("生产状态字段不完整")
    if value["宗门编号"] != record.entity_id or value["设施"] != facility.kind:
        raise SectProductionError("生产状态归属不符")
    if not isinstance(value["规则版本"], str) or not value["规则版本"]:
        raise SectProductionError("生产状态规则版本无效")
    _nonnegative_int(value["结算序号"], "生产状态结算序号")
    _selected_terrain(value, facility)
    return value


__all__ = ["SectProductionService"]
