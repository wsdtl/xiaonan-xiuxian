"""随机数量缩放：整数部分直取，小数部分按随机补齐。"""

from __future__ import annotations

from random import Random


def scaled_quantity(value: float, multiplier: float, source: Random) -> int:
    """按倍率缩放数量；结果非负，小数部分按随机补齐。"""

    scaled = max(0.0, float(value) * float(multiplier))
    quantity = int(scaled)
    fraction = scaled - quantity
    if fraction and source.random() < fraction:
        quantity += 1
    return quantity
