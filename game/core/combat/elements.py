"""五行 JSON 契约的公共解释函数。"""

from __future__ import annotations

import random
from collections.abc import Mapping
from typing import Any
from game.core.data import require_mapping, number

ELEMENTS = ("木", "火", "土", "金", "水")


def generate_five_elements(
    rules: Mapping[str, Any], source: random.Random
) -> dict[str, float]:
    """按 JSON 的主次定值规则生成一份总和为 100 的角色根性。"""

    generation = _require_mapping(rules.get("根性生成"), "五行.根性生成")
    if generation.get("算法") != "主次定值":
        raise ValueError("战斗核心不支持当前五行根性生成算法")
    main = _require_number(generation.get("主属性"), "五行.根性生成.主属性")
    secondary = _require_number(generation.get("次属性"), "五行.根性生成.次属性")
    remainder = _require_number(generation.get("余属性"), "五行.根性生成.余属性")
    values = [main, secondary, remainder, remainder, remainder]
    total = _require_number(generation.get("总和"), "五行.根性生成.总和")
    if abs(sum(values) - total) > 1e-6:
        raise ValueError("五行根性生成数值之和必须等于总和")
    order = list(ELEMENTS)
    source.shuffle(order)
    result = {element: 0.0 for element in ELEMENTS}
    for element, amount in zip(order, values, strict=True):
        result[element] = amount
    return result


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    return require_mapping(value, label, error=TypeError)


def _require_number(value: Any, label: str) -> float:
    return number(value, label, error=TypeError)


__all__ = ["ELEMENTS", "generate_five_elements"]
