"""宗门玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class SectFeatureError(RuntimeError):
    pass


@dataclass(frozen=True)
class SectAction:
    action_id: str
    command: str
    behavior: str
    style: str


@dataclass(frozen=True)
class SectMemberView:
    game_user_id: str
    name: str
    role: str


@dataclass(frozen=True)
class SectPage:
    page: str
    name: str = ""
    leader_name: str = ""
    entrance: str = ""
    space_id: str = ""
    space_name: str = ""
    members: tuple[SectMemberView, ...] = ()
    invitation_name: str = ""
    invitation_inviter_name: str = ""
    invitation_minutes: int = 0
    sect_level: int = 0
    maximum_sect_level: int = 0
    total_contribution: int = 0
    next_level_contribution: int | None = None
    production_multiplier: float = 1.0
    gathering_multiplier: float = 1.0
    facility_cost_multiplier: float = 1.0
    remaining_contribution: int | None = None
    craft_contribution_divisor: int | None = None


@dataclass(frozen=True)
class SectOperationResult:
    action: str
    target_name: str
    page: SectPage


SectKind = Literal["page", "format", "operation"]


@dataclass(frozen=True)
class SectEntry:
    """一次宗门根命令的结果；分支与参数合规由玩法判定。"""

    kind: SectKind
    page: SectPage | None = None
    operation: SectOperationResult | None = None


__all__ = [
    "SectAction",
    "SectEntry",
    "SectFeatureError",
    "SectMemberView",
    "SectOperationResult",
    "SectPage",
]
