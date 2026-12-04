"""按固定纪元与周期计算当前航道，不持有玩家或数据库状态。"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone

from plugins.xiuxian.game.core.data import (
    JsonDataError,
    JsonDataService,
    positive_int,
    require_mapping,
    sequence,
)

from ..service_base import InitializedService
from .contracts import (
    AstralPhase,
    AstralState,
    AstralStateError,
    AstralStatus,
)

ERROR = AstralStateError
EFFECT_KEYS = frozenset({"修炼效率", "采集效率", "灵气浓度"})
DATA_NAME = "航道"
DATASET = "航道"


class AstralService(InitializedService):
    """读取航道数据，按 UTC 时间返回当前航段。"""

    def __init__(self, data: JsonDataService) -> None:
        super().__init__(
            "航道核心尚未初始化",
            "航道核心已经初始化",
        )
        self._data = data
        self._epoch: datetime | None = None
        self._cycle_seconds = 0
        self._phases: tuple[AstralPhase, ...] = ()

    def initialize(self) -> AstralStatus:
        self._require_uninitialized()
        raw = self._data.dataset(DATASET).get(DATA_NAME)
        if not isinstance(raw, Mapping):
            raise JsonDataError("世界/规则/航道.json 必须是对象")
        unknown = set(raw) - {"纪元", "周期秒", "航段"}
        if unknown:
            raise JsonDataError(
                f"航道存在未知字段:{','.join(sorted(unknown))}"
            )
        epoch = _parse_epoch(raw.get("纪元"))
        cycle = positive_int(raw.get("周期秒"), "航道.周期秒")
        rows = sequence(raw.get("航段"), "航道.航段", allow_empty=False)
        phases: list[AstralPhase] = []
        total = 0
        seen: set[str] = set()
        for index, value in enumerate(rows, start=1):
            row = require_mapping(value, f"航道.航段[{index}]")
            unknown = set(row) - {"编号", "名称", "说明", "持续秒", "效果"}
            if unknown:
                raise JsonDataError(
                    f"航道.航段[{index}]存在未知字段:{','.join(sorted(unknown))}"
                )
            phase_id = _text(row.get("编号"), f"航道.航段[{index}].编号")
            if phase_id in seen:
                raise JsonDataError(f"航道航段编号重复:{phase_id}")
            seen.add(phase_id)
            name = _text(row.get("名称"), f"航道.航段[{index}].名称")
            description = _text(row.get("说明"), f"航道.航段[{index}].说明")
            duration = positive_int(
                row.get("持续秒"), f"航道.航段[{index}].持续秒"
            )
            effects_row = require_mapping(
                row.get("效果"), f"航道.航段[{index}].效果"
            )
            unknown_effects = set(effects_row) - EFFECT_KEYS
            if unknown_effects:
                raise JsonDataError(
                    f"航道.航段[{index}]使用未登记效果:"
                    f"{','.join(sorted(unknown_effects))}"
                )
            effects: dict[str, float] = {}
            for key, raw_effect in effects_row.items():
                number = _effect_number(raw_effect, f"航道.航段[{index}].效果.{key}")
                effects[str(key)] = number
            phases.append(
                AstralPhase(
                    phase_id,
                    name,
                    description,
                    duration,
                    effects,
                )
            )
            total += duration
        if not phases:
            raise JsonDataError("航道至少需要一个航段")
        if total != cycle:
            raise JsonDataError("航道航段持续秒之和必须等于周期秒")
        self._epoch = epoch
        self._cycle_seconds = cycle
        self._phases = tuple(phases)
        self._initialized = True
        return self.status()

    def status(self) -> AstralStatus:
        return AstralStatus(
            self._initialized,
            len(self._phases),
            self._cycle_seconds,
        )

    def phases(self) -> tuple[AstralPhase, ...]:
        """按固定顺序返回全部航段，供只读页面展示航线。"""
        if not self._initialized:
            raise AstralStateError("航道核心尚未初始化")
        return self._phases

    def current(self, now: datetime | None = None) -> AstralState:
        if not self._initialized or self._epoch is None:
            raise AstralStateError("航道核心尚未初始化")
        current = _utc(now)
        elapsed = (current - self._epoch).total_seconds() % self._cycle_seconds
        offset = 0
        selected = self._phases[-1]
        selected_start = self._cycle_seconds - selected.duration_seconds
        for index, phase in enumerate(self._phases):
            end = offset + phase.duration_seconds
            if elapsed < end or index == len(self._phases) - 1:
                selected = phase
                selected_start = offset
                break
            offset = end
        state_started = current - timedelta(seconds=elapsed - selected_start)
        state_ends = state_started + timedelta(seconds=selected.duration_seconds)
        next_phase = self._phases[(self._phases.index(selected) + 1) % len(self._phases)]
        cycle_index = int((current - self._epoch).total_seconds() // self._cycle_seconds)
        return AstralState(
            selected,
            cycle_index,
            state_started,
            state_ends,
            next_phase,
            state_ends,
        )

    def effect(self, name: str, now: datetime | None = None) -> float:
        return float(self.current(now).phase.effects.get(name, 1.0))


def _text(value: object, label: str) -> str:
    if not isinstance(value, str):
        raise JsonDataError(f"{label}必须是字符串")
    result = value.strip()
    if not result:
        raise JsonDataError(f"{label}不能为空")
    return result


def _effect_number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise JsonDataError(f"{label}必须是数字")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise JsonDataError(f"{label}必须是有限正数")
    return result


def _parse_epoch(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise JsonDataError("航道.纪元必须是非空字符串")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise JsonDataError("航道.纪元必须是 ISO 时间") from exc
    if parsed.tzinfo is None:
        raise JsonDataError("航道.纪元必须带时区")
    return parsed.astimezone(timezone.utc)


def _utc(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if not isinstance(value, datetime):
        raise AstralStateError("航道时间必须是 datetime")
    if value.tzinfo is None:
        raise AstralStateError("航道时间必须带时区")
    return value.astimezone(timezone.utc)
