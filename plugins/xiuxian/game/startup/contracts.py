"""启动契约校验：命令依赖的服务和守卫必须存在。

状态类型由所属服务声明，数据库按 state_type 定位。"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from plugins.xiuxian.game.core.data import JsonDataService


class _GuardOwner(Protocol):
    def validate_guard_rule(self, rule_name: str) -> None: ...


class StartupContractError(ValueError):
    """运行时组合不满足启动契约。"""


def validate_startup_contracts(
    player_state: _GuardOwner, data: JsonDataService | None = None,
) -> None:
    from plugins.xiuxian.game.cmd.command import registered_command_routes, registered_guard_rules

    validate_command_uniqueness(registered_command_routes())
    for rule_name in registered_guard_rules():
        player_state.validate_guard_rule(rule_name)
    if data is not None:
        # 网页文案键由页面模块导入时登记；这里逐键核对数据集，缺键或空句直接拒绝启动。
        from plugins.xiuxian.game.web.responses import validate_page_texts

        validate_page_texts(data)


def validate_command_uniqueness(
    commands: Iterable[tuple[str, str, str]],
) -> tuple[tuple[str, str, str], ...]:
    entries = tuple(commands)
    seen: dict[str, tuple[str, str, str]] = {}
    duplicates: list[str] = []
    for command, scope, module in entries:
        key = command.casefold()
        if key in seen:
            previous = seen[key]
            duplicates.append(f"{command} ({previous[1]}，{previous[2]} / {scope}，{module})")
        else:
            seen[key] = (command, scope, module)
    if duplicates:
        raise StartupContractError("游戏命令重复注册：\n" + "\n".join(duplicates))
    return entries


__all__ = ["StartupContractError", "validate_command_uniqueness", "validate_startup_contracts"]
