"""交易价格与总价的纯计划。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TradeCostPlan:
    unit_price: int
    quantity: int
    total_price: int


def reference_unit_price(reference: int, multiplier: float) -> int:
    """参考价 × 品级倍率，至少 1 灵石。"""

    return max(1, int(max(0, int(reference)) * float(multiplier)))


def plan_trade_cost(unit_price: int, quantity: int) -> TradeCostPlan:
    """购买总价：单价 × 数量；数量由调用方先行校验。"""

    unit = max(1, int(unit_price))
    count = max(1, int(quantity))
    return TradeCostPlan(unit, count, unit * count)
