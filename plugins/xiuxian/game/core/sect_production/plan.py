"""宗门生产周期与跨周期游标的纯计划。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from plugins.xiuxian.game.core.time_units import elapsed_units


@dataclass(frozen=True)
class ProductionCyclePlan:
    elapsed_seconds: int
    elapsed_cycles: int
    settled_cycles: int
    sequence_after: int
    settled_at: datetime
    remaining_seconds: int


def plan_production_cycles(
    *,
    last: datetime,
    current: datetime,
    period_seconds: int,
    catch_up_limit: int,
    sequence: int = 0,
) -> ProductionCyclePlan:
    """计算已过周期、可结算周期、跨周期游标与下一次剩余秒数。

    超过累计上限的周期不发放，但游标仍跨过全部已过周期；未满一轮的余时保留。
    """

    period = max(1, int(period_seconds))
    elapsed = max(0, int((current - last).total_seconds()))
    cycles = elapsed_units(elapsed, period)
    settled = min(max(0, int(catch_up_limit)), cycles)
    return ProductionCyclePlan(
        elapsed,
        cycles,
        settled,
        max(0, int(sequence)) + cycles,
        last + timedelta(seconds=cycles * period),
        period - (elapsed % period),
    )
