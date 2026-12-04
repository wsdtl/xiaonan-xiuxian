"""游戏命令统一注册入口。"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import count
from typing import Any

from launch.adapter import MessageHandler
from launch.adapter.command_cooldown import (
    COOLDOWN_FIELD,
    COOLDOWN_KEY_FIELD,
    COOLDOWN_NAME_FIELD,
)
from launch.adapter.context import MENTION_NONE
from launch.adapter.depends import call_with_dependencies
from message import send

from ..paths import current as current_game_paths
from .game_guard import GameGuardContext, run_game_guards
from .help_registry import HelpSpec, help_registry

COMMAND_SCOPES = frozenset({"通用", "专属", "后台"})


#: 命令冷却键的序号源：装饰器每条注册取一个，与名字/别名/模块/适配器全都无关，天然唯一。
_cooldown_serial = count()

@dataclass(frozen=True)
class _RegisteredCommand:
    routes: tuple[str, ...]
    scope: str
    module: str
    guard_rule: str


_registered_commands: list[_RegisteredCommand] = []


class GameCommand:
    """在底层命令注册器上统一收集游戏命令元数据。"""

    @staticmethod
    def fullmatch(
        cmd: object,
        *,
        priority: int = 100,
        block: bool = True,
        cooldown: float = 0,
        metadata: dict[str, Any] | None = None,
        allow_long: bool = False,
    ) -> Callable:
        return _register(
            MessageHandler.fullmatch,
            cmd,
            priority=priority,
            block=block,
            cooldown=cooldown,
            metadata=metadata,
            allow_long=allow_long,
        )

    @staticmethod
    def command(
        cmd: object,
        *,
        priority: int = 100,
        block: bool = True,
        cooldown: float = 0,
        metadata: dict[str, Any] | None = None,
    ) -> Callable:
        return _register(
            MessageHandler.command,
            cmd,
            priority=priority,
            block=block,
            cooldown=cooldown,
            metadata=metadata,
        )

    @staticmethod
    def regex(
        cmd: object,
        *,
        priority: int = 100,
        block: bool = True,
        cooldown: float = 0,
        metadata: dict[str, Any] | None = None,
    ) -> Callable:
        return _register(
            MessageHandler.regex,
            cmd,
            priority=priority,
            block=block,
            cooldown=cooldown,
            metadata=metadata,
        )


def _register(
    registrar: Callable[..., Callable],
    cmd: object,
    *,
    priority: int,
    block: bool,
    cooldown: float = 0,
    metadata: dict[str, Any] | None,
    allow_long: bool = False,
) -> Callable:
    is_regex = registrar is MessageHandler.regex
    if is_regex:
        routes = (
            (cmd,) if isinstance(cmd, re.Pattern)
            else tuple(cmd) if isinstance(cmd, Sequence)
            else ()
        )
        if not routes or any(not isinstance(route, re.Pattern) for route in routes):
            raise TypeError("正则命令 cmd 必须是正则表达式或正则表达式序列")
        route_names = tuple(route.pattern for route in routes)
    else:
        routes = route_names = _command_routes(cmd, allow_long=allow_long)
    command_key = route_names[0]
    command_metadata = dict(metadata or {})
    command_metadata["plugin"] = current_game_paths().plugin
    # 命令冷却：只在这一处写保留键。同一份 metadata 会交给这条命令的**每个别名**与**每个适配器**，
    # 所以别名之间自动共用同一个冷却键（换别名绕不过去）。没设冷却（cooldown=0）的命令不碰这份 dict。
    if cooldown > 0:
        command_metadata[COOLDOWN_FIELD] = float(cooldown)
        command_metadata[COOLDOWN_KEY_FIELD] = f"cd-{next(_cooldown_serial)}"
        command_metadata[COOLDOWN_NAME_FIELD] = command_key
    scope = _required_text(command_metadata, "scope")
    if scope not in COMMAND_SCOPES:
        raise ValueError(f"游戏命令 scope 必须是:{', '.join(sorted(COMMAND_SCOPES))}")
    guard_rule = _required_text(command_metadata, "guard_rule")
    hidden = bool(command_metadata.get("hidden", False))
    help_spec = _help_spec(command_metadata.get("help"))
    if scope == "后台" and (not hidden or help_spec is not None):
        raise ValueError("后台命令必须在 metadata 标记 hidden=True,且禁止登记玩家帮助")
    if help_spec is not None and hidden and not is_regex:
        raise ValueError("游戏命令不能同时登记帮助并标记为隐藏")
    if help_spec is None and not hidden:
        raise ValueError("游戏命令必须在 metadata 提供 help,或标记 hidden=True")

    def decorate(func: Callable) -> Callable:
        source_module = func.__module__
        if not is_regex:
            _registered_commands[:] = [
                entry
                for entry in _registered_commands
                if (entry.routes[0], entry.module) != (command_key, source_module)
            ]
        if help_spec is not None:
            help_registry.register(route_names, help_spec, source_module=source_module)

        # 游戏守卫在 handler 外层执行（游戏层，不经过框架分发）：
        # 框架层只负责命令匹配与 block 优先级，不认识玩家状态/空间这类游戏规则。
        async def wrapped(**context: Any) -> None:
            # 优先用本次命中规则的元数据：注册时那份不含运行时改动。
            decision = await run_game_guards(
                GameGuardContext(
                    message_context=context["message_context"],
                    command_metadata=context.get("metadata") or command_metadata,
                )
            )
            if decision.blocked:
                if decision.reply is not None:
                    await send(decision.reply, mention=MENTION_NONE)
                return
            await call_with_dependencies(func, context)

        for route in routes:
            registrar(
                cmd=route, priority=priority, block=block, metadata=command_metadata
            )(wrapped)
        _registered_commands.append(_RegisteredCommand(route_names, scope, source_module, guard_rule))
        return func

    return decorate


def _command_routes(cmd: object, *, allow_long: bool = False) -> tuple[str, ...]:
    values: Sequence[object] = (
        (cmd,) if isinstance(cmd, str) else cmd if isinstance(cmd, Sequence) else ()
    )
    if not values:
        raise TypeError("游戏命令 cmd 必须是字符串或字符串序列")
    routes = tuple(str(value or "").strip() for value in values)
    if any(not route or any(char.isspace() for char in route) for route in routes):
        raise ValueError("游戏命令必须是不含空白的非空字符串")
    if not allow_long and len(routes[0]) > 4:
        raise ValueError("游戏主命令最多四个字;长写法可放在 cmd 后续项")
    if len({route.casefold() for route in routes}) != len(routes):
        raise ValueError("同一 cmd 中不能重复声明命令")
    return routes


def _required_text(metadata: Mapping[str, Any], key: str) -> str:
    value = str(metadata.get(key) or "").strip()
    if not value:
        raise ValueError(f"游戏命令 metadata 缺少 {key}")
    return value


def _help_spec(value: object) -> HelpSpec | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise TypeError("游戏命令 metadata.help 必须是字典")
    return HelpSpec(
        category=value.get("category", ""),
        usage=tuple(value.get("usage") or ()),
        order=value.get("order", 100),
        text=value.get("text", ""),
    )


def registered_guard_rules() -> tuple[str, ...]:
    return tuple(sorted({entry.guard_rule for entry in _registered_commands}))


def registered_commands() -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (entry.routes[0], entry.scope, entry.module) for entry in _registered_commands
    )


def registered_command_routes() -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (route, entry.scope, entry.module)
        for entry in _registered_commands
        for route in entry.routes
    )


__all__ = [
    "COMMAND_SCOPES",
    "GameCommand",
    "registered_command_routes",
    "registered_commands",
    "registered_guard_rules",
]
