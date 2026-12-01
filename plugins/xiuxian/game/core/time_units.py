"""完整时间单位计算。"""

from __future__ import annotations


def elapsed_units(elapsed_seconds: int, unit_seconds: int) -> int:
    """已过完整单位数；时间与单位都做非负/至少 1 秒保护。"""

    elapsed = max(0, int(elapsed_seconds))
    seconds = max(1, int(unit_seconds))
    return elapsed // seconds


def completed_units(
    elapsed_seconds: int, unit_seconds: int, maximum_units: int
) -> int:
    """完整单位数并封顶到最大值。"""

    return min(max(0, int(maximum_units)), elapsed_units(elapsed_seconds, unit_seconds))
