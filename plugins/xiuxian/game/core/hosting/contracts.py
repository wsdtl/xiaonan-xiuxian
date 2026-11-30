"""托管核心微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime


class HostingError(RuntimeError):
    def __init__(self, code: str, *, activity_limit: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.activity_limit = activity_limit


@dataclass(frozen=True)
class HostingActivity:
    name: str
    state_id: str
    end_state_id: str
    start_command: str
    end_command: str


@dataclass(frozen=True)
class HostingServiceStatus:
    initialized: bool
    control_states: Mapping[str, str]
    activity_names: tuple[str, ...] = ()
    activity_seconds: int = 0
    maximum_seconds: int = 0
    maximum_activities: int = 0
    maximum_batch_units: int = 0


@dataclass(frozen=True)
class HostingSession:
    session_id: str
    mode: str
    leader_user_id: str
    participant_user_ids: tuple[str, ...]
    action_group_id: str
    activities: tuple[str, ...] = ()
    current_index: int = 0
    phase: str = "待开始"
    next_trigger_at: datetime | None = None
    expires_at: datetime | None = None
    cycle_count: int = 0
    execution_count: int = 0
    status: str = "运行中"
    last_error: str = ""
    last_message: str = ""
    batch_units: int = 0
    batch_activity: str = ""
    previous_activity: str = ""
    remaining_activities: Mapping[str, int] = field(default_factory=dict)

    @property
    def current_activity(self) -> str:
        if self.batch_activity:
            return self.batch_activity
        if not self.activities:
            return ""
        return self.activities[self.current_index % len(self.activities)]


@dataclass(frozen=True)
class HostingExecution:
    session_id: str
    leader_user_id: str
    participant_user_ids: tuple[str, ...]
    activity: str
    phase: str
    command: str
    request_id: str
    triggered_at: datetime
    units: int = 1


__all__ = [
    "HostingActivity",
    "HostingError",
    "HostingExecution",
    "HostingServiceStatus",
    "HostingSession",
]
