from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


class DuelError(RuntimeError):
    """切磋拒绝原因，或供日志记录的内部诊断。"""

    def __init__(self, detail: str = "", *, reason: str = "", participant: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.participant = participant


@dataclass(frozen=True)
class DuelStartCommand:
    game_user_id: str
    target_user_id: str
    request_id: str
    created_at: datetime | None = None


@dataclass(frozen=True)
class DuelChallenge:
    challenge_id: str
    game_user_id: str
    target_user_id: str
    target_leader_user_id: str
    user_participants: tuple[str, ...]
    target_participants: tuple[str, ...]
    expires_at: datetime
    replayed: bool


@dataclass(frozen=True)
class DuelResult:
    #: 本场战报编号；结算卡直接给一次链接，之后历史走 `战报`。
    report_id: str
    #: 发起者编号：切磋记录挂在发起者名下，所以结果本身要带着它。
    owner: str
    winner: str
    user_participants: tuple[str, ...]
    target_participants: tuple[str, ...]
    actions: int
    events: int
    replayed: bool


__all__ = ["DuelChallenge", "DuelError", "DuelResult", "DuelStartCommand"]
