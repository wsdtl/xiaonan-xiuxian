"""航道环境的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime


class AstralError(RuntimeError):
    """航道数据不可用。"""


class AstralStateError(AstralError):
    """航道状态不符合契约。"""


@dataclass(frozen=True)
class AstralPhase:
    phase_id: str
    name: str
    description: str
    duration_seconds: int
    effects: Mapping[str, float]


@dataclass(frozen=True)
class AstralState:
    phase: AstralPhase
    cycle_index: int
    started_at: datetime
    ends_at: datetime
    next_phase: AstralPhase
    next_starts_at: datetime


@dataclass(frozen=True)
class AstralStatus:
    initialized: bool
    phase_count: int
    cycle_seconds: int


__all__ = [
    "AstralError",
    "AstralPhase",
    "AstralService",
    "AstralState",
    "AstralStateError",
    "AstralStatus",
]

from .service import AstralService
