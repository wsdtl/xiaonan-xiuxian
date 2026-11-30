"""宗门同行玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class SectFollowFeatureError(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class SectFollowMemberView:
    game_user_id: str
    name: str
    role: str


@dataclass(frozen=True)
class SectFollowPage:
    page: str
    sect_name: str
    leader_name: str = ""
    members: tuple[SectFollowMemberView, ...] = ()
    maximum_members: int = 0


@dataclass(frozen=True)
class SectFollowResult:
    action: str
    target_name: str
    page: SectFollowPage | None


@dataclass(frozen=True)
class SectFollowAction:
    action_id: str
    command: str
    behavior: str
    style: str


SectFollowKind = Literal["page", "format", "result"]


@dataclass(frozen=True)
class SectFollowEntry:
    """一次宗门同行根命令的结果；分支与参数合规由玩法判定。"""

    kind: SectFollowKind
    page: SectFollowPage | None = None
    result: SectFollowResult | None = None


__all__ = [
    "SectFollowAction",
    "SectFollowEntry",
    "SectFollowFeatureError",
    "SectFollowMemberView",
    "SectFollowPage",
    "SectFollowResult",
]
