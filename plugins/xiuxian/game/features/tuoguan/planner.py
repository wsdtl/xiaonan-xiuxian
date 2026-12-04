"""托管批处理的自适应纯规划器。

只做“下一批做什么、做几个 5 分钟单位”的决策，不读数据库、不写状态。
资源比例接受 0..1 或 0..100；剩余活动计数按玩家计划里的活动条数计。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

RETREAT = "闭关"
EXPLORATION = "探险"
HERB = "采药"
MINE = "采矿"
FILL_ACTIVITIES = (HERB, MINE)
RESOURCE_NAMES = ("血气", "神魂", "精神")


@dataclass(frozen=True)
class LeaderPlanInputs:
    resources: Mapping[str, float]
    heavy_injury: bool
    recovery_pills: int | None


@dataclass(frozen=True)
class HostingBatchPlan:
    activity: str
    units: int
    reason: str


LOW_RESOURCE = 0.40
HIGH_RESOURCE = 0.60
RECOVERY_TARGET = 0.80
RECOVERY_PER_UNIT = 0.20
EXPLORATION_MAX_UNITS = 6
EXPLORATION_FLOOR = 0.35
#: 保守估计每个 5 分钟探险单位消耗 5% 上限；用于“预计跌破 35% 时减少”。
EXPLORATION_DRAIN_PER_UNIT = 0.05


def plan_batch(
    remaining: Mapping[str, int],
    remaining_seconds: int,
    resources: Mapping[str, float],
    *,
    heavy_injury: bool = False,
    recovery_pills: int | None = None,
    previous_activity: str = "",
    maximum_units: int = 10,
    activity_seconds: int = 300,
    exploration_max_units: int = EXPLORATION_MAX_UNITS,
    exploration_drain_per_unit: float = EXPLORATION_DRAIN_PER_UNIT,
) -> HostingBatchPlan | None:
    """返回 (activity, units, reason)；没有可执行批次时返回 None。

    recovery_pills 是保留输入：闭关恢复资源不依赖丹药，取不到时按有处理，
    不影响批次选择。previous_activity 用于批边界交叉，避免连续同名批次。
    """

    if remaining_seconds < activity_seconds:
        return None
    counts = {
        name: max(0, int(remaining.get(name, 0) or 0))
        for name in (RETREAT, EXPLORATION, HERB, MINE)
    }
    if not any(counts.values()):
        return None
    max_units = min(
        max(1, int(maximum_units)),
        max(0, int(remaining_seconds)) // max(1, int(activity_seconds)),
    )
    if max_units <= 0:
        return None
    ratios = {name: _ratio(resources.get(name, 1.0)) for name in RESOURCE_NAMES}
    lowest = min(ratios.values())
    units_by_activity = {
        name: min(count, max_units) for name, count in counts.items()
    }
    if counts[EXPLORATION]:
        units_by_activity[EXPLORATION] = _exploration_units(
            lowest,
            counts[EXPLORATION],
            max_units,
            min(EXPLORATION_MAX_UNITS, max(1, int(exploration_max_units))),
            float(exploration_drain_per_unit),
        )

    if lowest < LOW_RESOURCE or heavy_injury:
        if counts[RETREAT] > 0:
            units = _retreat_units(lowest, counts[RETREAT], max_units, heavy_injury)
            reason = "heavy_injury" if heavy_injury else "low_resources"
            return HostingBatchPlan(RETREAT, units, reason)
        fallback = _fallback(counts, (HERB, MINE, EXPLORATION))
        if fallback is None:
            return None
        return HostingBatchPlan(fallback, units_by_activity[fallback], "low_resources_fallback")

    if lowest >= HIGH_RESOURCE and not heavy_injury:
        if counts[EXPLORATION] > 0:
            if previous_activity == EXPLORATION:
                alternative = _other_fill(counts, previous_activity)
                if alternative is not None:
                    return HostingBatchPlan(
                        alternative,
                        units_by_activity[alternative],
                        "cross_after_exploration",
                    )
            return HostingBatchPlan(EXPLORATION, units_by_activity[EXPLORATION], "high_resources")
        fallback = _fallback(counts, (HERB, MINE, RETREAT))
        if fallback is None:
            return None
        return HostingBatchPlan(fallback, units_by_activity[fallback], "high_resources_fallback")

    choice = _choose_fill(counts, previous_activity)
    if choice is not None:
        reason = (
            "cross_batch"
            if previous_activity in FILL_ACTIVITIES and choice != previous_activity
            else "mid_resources"
        )
        return HostingBatchPlan(choice, units_by_activity[choice], reason)

    fallback = _fallback(counts, (RETREAT, EXPLORATION))
    if fallback is None:
        return None
    return HostingBatchPlan(fallback, units_by_activity[fallback], "mid_resources_fallback")


def _ratio(value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 1.0
    # 兼容 0..1 比例与 0..100 百分数两种调用。
    if number > 1.0:
        number /= 100.0
    return min(1.0, max(0.0, number))


def _retreat_units(
    lowest: float, remaining: int, max_units: int, heavy_injury: bool
) -> int:
    needed = math.ceil(max(0.0, RECOVERY_TARGET - lowest) / RECOVERY_PER_UNIT)
    if heavy_injury:
        needed = max(1, needed)
    return max(1, min(max_units, remaining, needed))


def _exploration_units(
    lowest: float,
    remaining: int,
    max_units: int,
    exploration_max_units: int,
    drain_per_unit: float,
) -> int:
    units = min(max_units, remaining, max(1, exploration_max_units))
    while (
        units > 1
        and drain_per_unit > 0
        and lowest - units * drain_per_unit < EXPLORATION_FLOOR
    ):
        units -= 1
    return units


def _choose_fill(
    counts: Mapping[str, int], previous_activity: str
) -> str | None:
    for activity in FILL_ACTIVITIES:
        if counts.get(activity, 0) <= 0:
            continue
        if activity != previous_activity:
            return activity
    for activity in FILL_ACTIVITIES:
        if counts.get(activity, 0) > 0:
            return activity
    return None


def _other_fill(
    counts: Mapping[str, int], previous_activity: str
) -> str | None:
    for activity in FILL_ACTIVITIES:
        if activity != previous_activity and counts.get(activity, 0) > 0:
            return activity
    return None


def _fallback(counts: Mapping[str, int], order: tuple[str, ...]) -> str | None:
    for activity in order:
        if counts.get(activity, 0) > 0:
            return activity
    return None


__all__ = [
    "EXPLORATION",
    "EXPLORATION_DRAIN_PER_UNIT",
    "EXPLORATION_FLOOR",
    "EXPLORATION_MAX_UNITS",
    "FILL_ACTIVITIES",
    "HERB",
    "HIGH_RESOURCE",
    "LOW_RESOURCE",
    "MINE",
    "RECOVERY_PER_UNIT",
    "RECOVERY_TARGET",
    "RESOURCE_NAMES",
    "RETREAT",
    "plan_batch",
]
