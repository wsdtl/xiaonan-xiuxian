"""解释宗门资源生产 JSON，并原子结算灵脉与灵田产出。"""

from __future__ import annotations

from game.core.sect import SectMember, SectService
from game.core.database import (
    SharedEntityRecord,
    DatabaseService,
    IdempotencyConflictError,
    SharedConstraintError,
    SharedEntityMutation,
    StateConflictError,
    TransactionCommand,
)

import hashlib
import random
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

from game.core.asset import AssetEntry, AssetService
from game.core.data import (
    JsonDataError,
    JsonDataService,
    require_mapping,
    nonempty_text,
    nonnegative_int,
    positive_int,
)
from game.core.location import LocationService
from game.core.pool import PoolService
from game.core.sect_assets import SectAssetError, SectAssetService
from game.core.sect_progress import SectProgressService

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
        progress: SectProgressService | None = None,
    ) -> None:
        self._data = data
        self._database = database
        self._sect = sect
        self._assets = assets
        self._asset = asset
        self._pool = pool
        self._location = location
        self._progress = progress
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
        current = _utc(now)
        record = await self._database.get_shared_entity(
            _ENTITY_TYPES[facility.kind], member.sect_id
        )
        return self._view_from_record(facility, member.role, record, current)

    async def collect(
        self,
        kind: str,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
    ) -> SectProductionResult:
        member, facility = await self._context(kind, game_user_id)
        current = _utc(now)
        entity_type = _ENTITY_TYPES[facility.kind]
        record = await self._database.get_shared_entity(entity_type, member.sect_id)
        if record is None:
            return await self._initialize_shared_entity(
                game_user_id, request_id, current, entity_type, facility, member
            )
        value = require_mapping(record.value, entity_type)
        last = _time(value.get("上次结算时间"), f"{entity_type }.上次结算时间")
        sequence = _nonnegative_int(value.get("结算序号"), f"{entity_type }.结算序号")
        terrain = _selected_terrain(value, facility)
        cycles = min(
            facility.catch_up_limit,
            max(0, int((current - last).total_seconds() // facility.period_seconds)),
        )
        if cycles == 0:
            view = self._view_from_record(facility, member.role, record, current)
            return SectProductionResult(view, False, 0, (), 0, 0, False)
        multiplier = 1.0
        if self._progress is not None:
            multiplier = (
                await self._progress.snapshot(member.sect_id)
            ).production_multiplier
        outputs, spirit_stones = self._roll(
            facility, member.sect_id, sequence, cycles, multiplier, terrain
        )
        leader_gain, spirit_stones_after = await self._assets.plan_leader_gain(
            member.sect_id,
            spirit_stones,
            tuple(
                AssetEntry(
                    "基础物品",
                    item.category,
                    item.content_id,
                    "",
                    item.name,
                    item.grade_id,
                    item.grade_name,
                    item.quantity,
                )
                for item in outputs
                if item.category != "灵石"
            ),
        )
        settled_at = last + timedelta(seconds=cycles * facility.period_seconds)
        next_value = _state_value(
            member.sect_id,
            facility.kind,
            settled_at,
            self._rule_version,
            sequence=sequence + cycles,
            terrain=terrain,
        )
        operations = (
            *leader_gain,
            SharedEntityMutation(
                entity_type, member.sect_id, next_value, record.version
            ),
        )
        payload = {
            "宗门编号": member.sect_id,
            "设施": facility.kind,
            "轮数": cycles,
            "产出": [
                {
                    "类别": item.category,
                    "编号": item.content_id,
                    "品级": item.grade_id,
                    "数量": item.quantity,
                }
                for item in outputs
            ],
            "灵石": spirit_stones,
            "结算序号": sequence + cycles,
            "规则版本": self._rule_version,
        }
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    _request(request_id),
                    f"{facility .kind }收取",
                    tuple(operations),
                    payload,
                )
            )
        except IdempotencyConflictError as exc:
            raise SectProductionError("请求编号已经用于其他操作") from exc
        except (StateConflictError, SharedConstraintError, SectAssetError) as exc:
            raise SectProductionError("宗门资源刚刚发生变化，请重新收取") from exc
        after = self._view_from_values(facility, member.role, next_value, current)
        return SectProductionResult(
            after,
            False,
            cycles,
            outputs,
            spirit_stones,
            spirit_stones_after,
            receipt.replayed,
        )

    async def _initialize_shared_entity(
        self,
        game_user_id: str,
        request_id: str,
        current: datetime,
        entity_type: str,
        facility: object,
        member: object,
    ) -> SectProductionResult:
        """首次采集：先把宗门资源生产状态建出来，再返回这一格的结果。"""

        baseline = _state_value(
            member.sect_id, facility.kind, current, self._rule_version
        )
        try:
            receipt = await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    _request(request_id),
                    f"{facility .kind }初始化",
                    (SharedEntityMutation(entity_type, member.sect_id, baseline, 0),),
                    {
                        "宗门编号": member.sect_id,
                        "设施": facility.kind,
                        "初始化": True,
                    },
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectProductionError("宗门资源生产状态刚刚发生变化，请重试") from exc
        view = SectProductionView(
            facility,
            member.role,
            self._sect.is_leader(member.role),
            True,
            current,
            0,
            facility.period_seconds,
        )
        return SectProductionResult(view, True, 0, (), 0, 0, receipt.replayed)

    async def select_terrain(
        self,
        kind: str,
        game_user_id: str,
        request_id: str,
        terrain: str,
        *,
        now: datetime | None = None,
    ) -> SectProductionView:
        """给灵脉/灵田选定一处地形，之后按该地形的矿池/灵植池产出。"""

        chosen = _terrain_choice(self._facility(kind), terrain)
        return await self._write_terrain(kind, game_user_id, request_id, chosen, now)

    async def clear_terrain(
        self,
        kind: str,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
    ) -> SectProductionView:
        """清空灵脉/灵田地形，回到该设施原本的全池随机。"""

        return await self._write_terrain(kind, game_user_id, request_id, "", now)

    async def _write_terrain(
        self,
        kind: str,
        game_user_id: str,
        request_id: str,
        terrain: str,
        now: datetime | None,
    ) -> SectProductionView:
        member, facility = await self._context(kind, game_user_id)
        if not facility.terrain_options:
            raise SectProductionError(f"{facility .kind }不能选定地形")
        entity_type = _ENTITY_TYPES[facility.kind]
        record = await self._database.get_shared_entity(entity_type, member.sect_id)
        if record is None:
            raise SectProductionError(
                f"{facility .kind }尚未开启，请先发送：{facility .kind } 开启"
            )
        current = _utc(now)
        value = require_mapping(record.value, entity_type)
        last = _time(value.get("上次结算时间"), f"{entity_type }.上次结算时间")
        sequence = _nonnegative_int(value.get("结算序号"), f"{entity_type }.结算序号")
        next_value = _state_value(
            member.sect_id,
            facility.kind,
            last,
            self._rule_version,
            sequence=sequence,
            terrain=terrain,
        )
        try:
            await self._database.commit(
                TransactionCommand(
                    game_user_id,
                    _request(request_id),
                    f"{facility .kind }选地形",
                    (
                        SharedEntityMutation(
                            entity_type, member.sect_id, next_value, record.version
                        ),
                    ),
                    {
                        "宗门编号": member.sect_id,
                        "设施": facility.kind,
                        _TERRAIN_KEY: terrain,
                        "规则版本": self._rule_version,
                    },
                )
            )
        except (
            SharedConstraintError,
            StateConflictError,
            IdempotencyConflictError,
        ) as exc:
            raise SectProductionError("宗门资源生产状态刚刚发生变化，请重试") from exc
        return self._view_from_values(facility, member.role, next_value, current)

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
            raise JsonDataError(f"未知宗门资源设施：{kind }")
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
                raise JsonDataError(f"宗门{kind }可选地形必须是{label }：{name }")
            if pools.get(name) != "基础物品":
                raise JsonDataError(f"宗门{kind }可选地形不是已登记的{label }：{name }")
            for item_id in self._data.pool_members((name,), "基础物品"):
                record = self._data.entity_record("基础物品", item_id)
                if record.number_category != expected:
                    raise JsonDataError(
                        f"{label }混入了非{expected }：{name }/{item_id }"
                    )
        return options

    async def _context(
        self,
        kind: str,
        game_user_id: str,
    ) -> tuple[SectMember, SectProductionFacility]:
        facility = self._facility(kind)
        member = await self._sect.membership(game_user_id)
        if member is None:
            raise SectProductionError("尚未加入宗门")
        if not self._sect.is_leader(member.role):
            raise SectProductionError(_LEADER_DENIED)
        sect = await self._sect.sect(member.sect_id)
        current = await self._location.current(game_user_id)
        if (
            sect is None
            or current.space_type != "芥子空间"
            or current.space_id != sect.space_id
        ):
            raise SectProductionError("只有在本宗园区才能使用资源设施")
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
                stones += _scaled_quantity(
                    rng.randint(*facility.primary_range) * facility.base_multiplier,
                    multiplier,
                    rng,
                )
                category = "灵矿"
                quantity = _scaled_quantity(
                    rng.randint(*facility.material_range) * facility.base_multiplier,
                    multiplier,
                    rng,
                )
            else:
                category = "灵植"
                quantity = _scaled_quantity(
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
        )
        return outputs, stones

    def _draw_item(self, category: str, terrain: str, seed: int) -> str:
        """抽一件产出物：灵田选了地形就只从那个池里抽，否则沿用原来的全池。"""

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
        return self._view_from_values(facility, role, record.value, current)

    def _view_from_values(
        self,
        facility: SectProductionFacility,
        role: str,
        value: Mapping[str, object],
        current: datetime,
    ) -> SectProductionView:
        last = _time(value.get("上次结算时间"), f"{facility .kind }.上次结算时间")
        pending = min(
            facility.catch_up_limit,
            max(0, int((current - last).total_seconds() // facility.period_seconds)),
        )
        elapsed = max(0, int((current - last).total_seconds()))
        remaining = facility.period_seconds - (elapsed % facility.period_seconds)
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
    version: int,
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
    """读已保存的地形；不在当前可选清单里的（改名后的旧档）按未选处理。"""

    stored = str(value.get(_TERRAIN_KEY) or "").strip()
    return stored if stored in facility.terrain_options else ""


def _terrain_choice(facility: SectProductionFacility, value: str) -> str:
    """把玩家给的地形收成池名，并核到该设施声明的可选地形上。"""

    if not facility.terrain_options:
        raise SectProductionError(f"{facility .kind }不能选定地形")
    name = str(value or "").strip()
    if not name:
        raise SectProductionError(f"{facility .kind }地形不能为空")
    prefix = "灵植-" if facility.kind == "灵田" else "灵矿-"
    pool = name if name.startswith(prefix) else f"{prefix }{name }"
    if pool not in facility.terrain_options:
        raise SectProductionError(f"未知{facility .kind }地形：{name }")
    return pool


def _seed(version: int, sect_id: str, kind: str, sequence: int) -> int:
    raw = f"{version }|{sect_id }|{kind }|{sequence }".encode()
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def _utc(value: object) -> datetime:
    result = value or datetime.now(timezone.utc)
    if result.tzinfo is None:
        return result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _time(value: object, label: str) -> datetime:
    try:
        result = datetime.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise SectProductionError(f"{label }格式错误") from exc
    return _utc(result)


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


def _scaled_quantity(value: float, multiplier: float, source: random.Random) -> int:
    scaled = float(value) * multiplier
    quantity = int(scaled)
    fraction = scaled - quantity
    if fraction and source.random() < fraction:
        quantity += 1
    return max(1, quantity)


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
        raise SectProductionError(f"物品缺少名称：{content_id }")
    return name


__all__ = ["SectProductionService"]
