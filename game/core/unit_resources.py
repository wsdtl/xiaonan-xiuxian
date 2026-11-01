"""单位三资源快照：血气、神魂、精神，当前值与上限必须成套出现。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UnitResources:
    health: float
    spirit: float
    soul: float
    health_max: float
    spirit_max: float
    soul_max: float

    def __post_init__(self) -> None:
        for field in (
            "health",
            "spirit",
            "soul",
            "health_max",
            "spirit_max",
            "soul_max",
        ):
            if float(getattr(self, field)) < 0:
                raise ValueError(f"单位资源不能为负：{field}")
        for field in ("health_max", "spirit_max", "soul_max"):
            if float(getattr(self, field)) <= 0:
                raise ValueError(f"单位资源上限必须为正：{field}")


__all__ = ["UnitResources"]
