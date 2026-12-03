"""五行 JSON 契约的公共解释函数。"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import Any

from plugins.xiuxian.game.core.data import require_mapping, number

#: 参战者未生成根性时的默认五行：五根各 20、合计 100。
DEFAULT_FIVE_ELEMENTS: Mapping[str, float] = MappingProxyType(
    {"木": 20, "火": 20, "土": 20, "金": 20, "水": 20}
)


def default_five_elements() -> dict[str, float]:
    """返回一份新的默认五行；dataclass 的 `default_factory` 用它，避免共享可变默认值。"""

    return dict(DEFAULT_FIVE_ELEMENTS)


def root_elements(rules: Mapping[str, Any]) -> tuple[str, ...]:
    """五行根性：`五行.属性集合` 去掉显式声明的 `五行.中性属性`。

    属性集合是唯一词汇表（含中性属性，供「属性构成」使用）；根性不再单独
    存一份，避免同一组名字在 data 里写两遍。根性生成与参战者校验都读这一份。
    """

    return _element_contract(rules)[0]


def neutral_element(rules: Mapping[str, Any]) -> str:
    """属性集合里的中性属性（无相）：由 `五行.中性属性` 显式声明。"""

    return _element_contract(rules)[1]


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
    order = list(root_elements(rules))
    values = [main, secondary, *([remainder] * (len(order) - 2))]
    total = _require_number(generation.get("总和"), "五行.根性生成.总和")
    if abs(sum(values) - total) > 1e-6:
        raise ValueError("五行根性生成数值之和必须等于总和")
    source.shuffle(order)
    result = {element: 0.0 for element in order}
    for element, amount in zip(order, values, strict=True):
        result[element] = amount
    return result


def _element_contract(rules: Mapping[str, Any]) -> tuple[tuple[str, ...], str]:
    """校验并返回 `(根性集合, 中性属性)`；两个读取入口共用同一份形状校验。"""

    elements = _element_names(rules, "属性集合")
    neutral = _name(rules.get("中性属性"), "五行.中性属性")
    if neutral not in elements:
        raise ValueError("五行.中性属性必须取自属性集合")
    root = tuple(name for name in elements if name != neutral)
    if len(root) != 5:
        raise ValueError("五行.属性集合除中性属性外必须恰好五项根性")
    return root, neutral


def _element_names(rules: Mapping[str, Any], key: str) -> tuple[str, ...]:
    rows = rules.get(key)
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or not rows:
        raise ValueError(f"五行.{key}必须是非空数组")
    names = tuple(str(item) for item in rows)
    if any(not name for name in names):
        raise ValueError(f"五行.{key}不能包含空名称")
    if len(names) != len(set(names)):
        raise ValueError(f"五行.{key}不能重复")
    return names


def _name(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}必须是非空字符串")
    return value.strip()


def _require_mapping(value: Any, label: str) -> Mapping[str, Any]:
    return require_mapping(value, label, error=TypeError)


def _require_number(value: Any, label: str) -> float:
    return number(value, label, error=TypeError)


__all__ = [
    "DEFAULT_FIVE_ELEMENTS",
    "default_five_elements",
    "generate_five_elements",
    "neutral_element",
    "root_elements",
]
