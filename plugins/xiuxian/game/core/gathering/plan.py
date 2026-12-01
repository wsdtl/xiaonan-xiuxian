"""采集掉落与保底的纯计算计划。"""

from __future__ import annotations

from dataclasses import dataclass
from random import Random


@dataclass(frozen=True)
class GatheringRollPlan:
    """一次开始采集的掉落判定计划。"""

    unit_hits: tuple[bool, ...]
    next_misses: int
    triggered: bool


def scaled_quantity(value: int, multiplier: float, source: Random) -> int:
    """按倍率缩放单次数量；小数部分按随机补齐，保持可复现。"""

    scaled = max(0.0, float(value) * float(multiplier))
    quantity = int(scaled)
    fraction = scaled - quantity
    if fraction and source.random() < fraction:
        quantity += 1
    return quantity


def completed_units(elapsed_seconds: int, unit_seconds: int, maximum_units: int) -> int:
    """按完整单位取整，并封顶到会话允许的最大单位数。"""

    elapsed = max(0, int(elapsed_seconds))
    seconds = max(1, int(unit_seconds))
    maximum = max(0, int(maximum_units))
    return min(maximum, elapsed // seconds)


def plan_drop_hits(
    *,
    source: Random,
    drop_percent: int,
    pity_batches: int,
    unit_limit: int,
    use_pity: bool,
    misses: int = 0,
) -> GatheringRollPlan:
    """按主动/托管分别判定每个采集单位是否掉落。

    主动采集只判一次并推进保底；托管采集逐单位判定、不读写保底。
    """

    if use_pity:
        hit = misses >= pity_batches or source.randrange(100) < drop_percent
        next_misses = 0 if hit else min(misses + 1, pity_batches)
        return GatheringRollPlan((hit,), next_misses, misses >= pity_batches)
    hits = tuple(
        source.randrange(100) < drop_percent for _ in range(unit_limit)
    )
    return GatheringRollPlan(hits, misses, False)
