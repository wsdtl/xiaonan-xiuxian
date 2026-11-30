"""统一使用入口的稳定契约：档案、计划、结果与端口。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal


class UseError(ValueError):
    """使用指称不合法，或当前档案不能执行。"""

    def __init__(self, message: str = "", *, code: str = "", subject: str = "") -> None:
        super().__init__(message or code)
        self.code = code
        self.subject = subject


@dataclass(frozen=True)
class UseAction:
    label: str
    command: str


class UseChoiceError(UseError):
    """领域要求选择完整物品身份；网关原样展示可执行动作。"""

    def __init__(self, message: str, actions: tuple[UseAction, ...]) -> None:
        super().__init__(message)
        self.actions = actions


@dataclass(frozen=True)
class UseProfile:
    prefix: str
    mode: str
    effect: str = ""
    port: str = ""
    target: str = "无"
    target_default: str = ""
    position: str = "无"
    grade: str = "可选"
    location: str = ""
    redirect_kind: str = ""
    commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class UseRequest:
    game_user_id: str
    request_id: str
    item_id: str
    name: str = ""
    grade: str = ""
    treasure: str = ""
    target: str = ""
    position: int = 0
    extra: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class UseOption:
    target: str
    position: int
    label: str


@dataclass(frozen=True)
class UseDescription:
    display: str
    options: tuple[UseOption, ...] = ()
    target_default: str = ""
    position_default: str = ""


@dataclass(frozen=True)
class UsePlan:
    request: UseRequest
    profile: UseProfile
    description: UseDescription


@dataclass(frozen=True)
class UseRedirect:
    kind: str
    commands: tuple[str, ...] = ()


UseKind = Literal["branch", "redirect", "outcome"]


@dataclass(frozen=True)
class UseEntry:
    """一次使用根命令的结果；分支与参数合规由玩法判定。"""

    kind: UseKind
    redirect: UseRedirect | None = None
    result: object | None = None
    commands: tuple[str, ...] = ()
    actions: tuple[UseAction, ...] = ()


@dataclass(frozen=True)
class UsePort:
    describe: Callable[[UseRequest], Awaitable[UseDescription]]
    execute: Callable[[UseRequest], Awaitable[object]]


__all__ = [
    "UseAction",
    "UseDescription",
    "UseEntry",
    "UseError",
    "UseOption",
    "UsePlan",
    "UsePort",
    "UseProfile",
    "UseRedirect",
    "UseRequest",
]
