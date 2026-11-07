"""战斗有效属性上限。

最高值是有效上限，不是属性存储硬上限：派生可以先把超出的部分转走，
最后由这一层把每个属性折回它自己的有效区间。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class AttributeLimit:
    minimum: float
    maximum: float

    def apply(self, value: float) -> float:
        return max(self.minimum, min(self.maximum, float(value)))


class EffectiveLimits:
    """按属性定义统一截断有效值，不写任何具体战斗规则。"""

    def __init__(self, limits: Mapping[str, AttributeLimit]) -> None:
        self._limits = dict(limits)

    @classmethod
    def from_definitions(
        cls, definitions: Mapping[str, Mapping[str, object]]
    ) -> "EffectiveLimits":
        limits: dict[str, AttributeLimit] = {}
        for name, definition in definitions.items():
            minimum = float(definition.get("最低值", 0.0))
            maximum = float(definition.get("最高值", minimum))
            limits[str(name)] = AttributeLimit(minimum, maximum)
        return cls(limits)

    def apply(self, values: Mapping[str, float]) -> dict[str, float]:
        result = {str(key): float(value) for key, value in values.items()}
        for key, limit in self._limits.items():
            if key in result:
                result[key] = limit.apply(result[key])
        return result

    def limit(self, name: str) -> AttributeLimit | None:
        return self._limits.get(name)
