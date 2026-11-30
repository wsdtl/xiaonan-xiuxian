"""玩家状态核心微服务的稳定公共契约。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from plugins.xiuxian.game.core.database import StateMutation


class PlayerStateError(RuntimeError):
    """玩家状态无法完成请求。"""


class PlayerStateRuleError(PlayerStateError, ValueError):
    """玩家状态 JSON 或持久化快照不符合正式规则。"""


class PlayerStateConflictError(PlayerStateError):
    """当前状态不允许目标转换。"""


class PlayerStateCharacterMissingError(PlayerStateError):
    """用户尚未创建人物。"""


@dataclass(frozen=True)
class PlayerStateServiceStatus:
    initialized: bool
    initial_states: Mapping[str, str]
    state_count: int
    guard_rule_count: int


@dataclass(frozen=True)
class StateSlot:
    state_type: str
    state_id: str
    name: str
    context: Mapping[str, Any]


@dataclass(frozen=True)
class PlayerStateSnapshot:
    game_user_id: str
    states: Mapping[str, StateSlot]
    version: int
    updated_at: str


@dataclass(frozen=True)
class PublicPlayerState:
    game_user_id: str
    appears_nearby: bool
    names: tuple[str, ...]


@dataclass(frozen=True)
class StateContextUpdateCommand:
    game_user_id: str
    state_type: str
    context: Mapping[str, Any]
    expected_state_id: str
    expected_version: int | None = None


@dataclass(frozen=True)
class StateTransitionCommand:
    game_user_id: str
    request_id: str
    state_type: str
    target_state_id: str
    context: Mapping[str, Any] = field(default_factory=dict)
    expected_version: int | None = None


@dataclass(frozen=True)
class StateTransitionResult:
    game_user_id: str
    state_type: str
    previous_state_id: str
    current_state_id: str
    version: int
    replayed: bool


@dataclass(frozen=True)
class StateTransitionPlan:
    game_user_id: str
    state_type: str
    previous_state_id: str
    current_state_id: str
    mutation: StateMutation


class StateGuardFailureKind(StrEnum):
    CHARACTER_EXISTS = "已建档"
    CHARACTER_MISSING = "未建档"
    STATE = "状态不符"
    ACTIVITY = "活动中"
    LIFE = "血气耗尽"
    RESOURCE = "资源不足"


@dataclass(frozen=True)
class StateGuardFailure:
    kind: StateGuardFailureKind
    name: str = ""
    current_state: str = ""
    allowed_states: tuple[str, ...] = ()
    activity: str = ""
    progress_command: str = ""
    following: bool = False
    leading: bool = False

    @property
    def reason(self) -> str:
        """领域事务和已有异常接口沿用的文本。"""
        match self.kind:
            case StateGuardFailureKind.CHARACTER_EXISTS:
                return "已经创建人物"
            case StateGuardFailureKind.CHARACTER_MISSING:
                return "尚未创建人物"
            case StateGuardFailureKind.STATE:
                return f"{self.name}为{self.current_state}，需要" + "或".join(self.allowed_states)
            case StateGuardFailureKind.ACTIVITY:
                if self.following:
                    prefix = "正在跟随领队"
                elif self.leading:
                    prefix = "正在带领同行修士"
                else:
                    prefix = "正在"
                return f"{prefix}{self.activity}。当前不能执行该行动，可使用“{self.progress_command}”查看进度"
            case StateGuardFailureKind.LIFE:
                return "血气已经耗尽，请先闭关恢复后再行动"
            case StateGuardFailureKind.RESOURCE:
                return f"{self.name}不足，当前无法行动"
        raise ValueError(f"未知状态守卫拒绝类型: {self.kind}")


@dataclass(frozen=True)
class StateGuardResult:
    allowed: bool
    failures: tuple[StateGuardFailure, ...] = ()
    current_states: Mapping[str, str] = field(default_factory=dict)

    @property
    def reason(self) -> str:
        return "；".join(failure.reason for failure in self.failures)


__all__ = [
    "PlayerStateCharacterMissingError",
    "PlayerStateConflictError",
    "PlayerStateError",
    "PlayerStateRuleError",
    "PlayerStateServiceStatus",
    "PlayerStateSnapshot",
    "PublicPlayerState",
    "StateContextUpdateCommand",
    "StateGuardFailure",
    "StateGuardFailureKind",
    "StateGuardResult",
    "StateSlot",
    "StateTransitionCommand",
    "StateTransitionPlan",
    "StateTransitionResult",
]
