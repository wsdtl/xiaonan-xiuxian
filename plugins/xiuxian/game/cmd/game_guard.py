"""游戏命令前置守卫（游戏层，不经过框架）。

框架层只负责冷却这类通用守卫；玩家状态、空间路由这类业务规则由游戏层
自己注册、自己执行（在 `GameCommand` 包装的 handler 外层），框架层不感知。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from inspect import isawaitable
from itertools import count
from typing import Any

from launch.adapter.context import MessageContext
from message import RawText


@dataclass(frozen=True)
class GameGuardContext:
    """一次游戏守卫检查需要的上下文。"""

    message_context: MessageContext
    command_metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def game_user_id(self) -> str:
        return self.message_context.game_user_id

    @property
    def cmd(self) -> str:
        return self.message_context.command

    @property
    def message(self) -> str:
        return self.message_context.message

    @property
    def raw_message(self) -> str:
        return self.message_context.raw_message

    @property
    def conversation_type(self) -> str:
        return self.message_context.conversation_type


@dataclass(frozen=True)
class GameGuardDecision:
    """守卫检查结果。"""

    blocked: bool = False
    reply: object | None = None
    reason: str = ""

    @staticmethod
    def allow() -> GameGuardDecision:
        return GameGuardDecision()

    @staticmethod
    def block(reply: object | None = None, reason: str = "") -> GameGuardDecision:
        return GameGuardDecision(blocked=True, reply=reply, reason=reason)


@dataclass(frozen=True)
class GameGuardEntry:
    """一条已注册的游戏守卫。"""

    name: str
    priority: int
    order: int
    guard: Callable[[GameGuardContext], Any]


_guard_order = count()
_guards: dict[str, GameGuardEntry] = {}


def register_game_guard(
    name: str,
    guard: Callable[[GameGuardContext], Any],
    *,
    priority: int = 0,
) -> None:
    """注册一条游戏守卫；同名覆盖，避免重复叠加。"""

    normalized_name = str(name or "").strip()
    if not normalized_name:
        raise ValueError("游戏守卫 name 不能为空")
    old = _guards.get(normalized_name)
    order = old.order if old is not None else next(_guard_order)
    _guards[normalized_name] = GameGuardEntry(
        name=normalized_name,
        priority=int(priority),
        order=order,
        guard=guard,
    )


def unregister_game_guard(name: str) -> None:
    _guards.pop(str(name or "").strip(), None)


def registered_game_guards() -> tuple[GameGuardEntry, ...]:
    """已注册游戏守卫，按执行顺序排序。"""

    return tuple(sorted(_guards.values(), key=lambda item: (-item.priority, item.order)))


async def run_game_guards(context: GameGuardContext) -> GameGuardDecision:
    """按优先级执行游戏守卫；任一拦截即停。"""

    for entry in registered_game_guards():
        try:
            decision = entry.guard(context)
            if isawaitable(decision):
                decision = await decision
        except Exception:  # noqa: BLE001 - 守卫破坏必须失败关闭
            return GameGuardDecision.block(
                _guard_error_message(),
                reason=f"游戏守卫执行失败：{entry.name}",
            )
        normalized = _normalize_decision(decision)
        if normalized.blocked:
            return normalized
    return GameGuardDecision.allow()


def _normalize_decision(decision: object) -> GameGuardDecision:
    if isinstance(decision, GameGuardDecision):
        return decision
    return GameGuardDecision.block(_guard_error_message(), reason="游戏守卫返回了无效结果")


def _guard_error_message() -> RawText:
    return RawText("当前状态：暂不可用。命令暂时无法执行，请稍后重试。")


__all__ = [
    "GameGuardContext",
    "GameGuardDecision",
    "GameGuardEntry",
    "register_game_guard",
    "registered_game_guards",
    "run_game_guards",
    "unregister_game_guard",
]
