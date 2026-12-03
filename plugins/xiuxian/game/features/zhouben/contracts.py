"""周本玩法与命令层共用的契约。"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class Challenge:
    tier: str
    level: int
    role: Mapping[str, Any]
    grade: str
    weapon_stage: str
    experience: int


@dataclass(frozen=True)
class WeeklyEvent:
    id: str
    name: str
    description: str
    boss: Mapping[str, Any]
    build: tuple[tuple[str, str, Mapping[str, Any]], ...]
    weapon: Mapping[str, Any]
    challenges: Mapping[str, Challenge]
    opens: datetime | None
    closes: datetime | None
    drops: tuple[tuple[str, str, str, int], ...]
    count: int


@dataclass(frozen=True)
class WeeklyPreview:
    event: WeeklyEvent
    challenge: Challenge
    grade_name: str
    players: tuple[str, ...]
    companions: tuple[str, ...]
    can_start: bool
