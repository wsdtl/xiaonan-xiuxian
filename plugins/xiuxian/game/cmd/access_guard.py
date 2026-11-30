"""游戏命令的玩家状态守卫。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features import _command_access
from plugins.xiuxian.game.features._command_access import StateGuardFailure, StateGuardFailureKind
from launch.adapter import (
    CommandGuardContext,
    CommandGuardDecision,
    register_command_guard,
    unregister_command_guard,
)
from message import RawImage, RawMedia, RawText, RenderedTemplate
from message.md_templates import markdown_literal
from plugins.xiuxian.game.paths import current as current_game_paths
from plugins.xiuxian.game.md_branch import load_branch

GAME_GUARD_NAME = "plugins.xiuxian.game.player_state"
GAME_GUARD_PRIORITY = 1000
SPACE_GUARD_NAME = "plugins.xiuxian.game.space"


async def is_hosting(game_user_id: str) -> bool:
    return await _command_access.is_hosting(current_game_services().core.player_state, game_user_id)


async def game_access_guard(context: CommandGuardContext) -> CommandGuardDecision:
    metadata = context.command_metadata
    plugin = current_game_paths().plugin
    if metadata.get("plugin") != plugin:
        return CommandGuardDecision.allow()
    rule_name = str(metadata.get("guard_rule") or "").strip()
    if not rule_name:
        return _block_fixed("缺少规则")
    game_user_id = context.message_context.game_user_id
    services = current_game_services()
    request_id = getattr(context.message_context, "request_id", "")
    result = await _command_access.authorize_command(
        services.core.database,
        services.core.player_state,
        services.core.hosting,
        game_user_id=game_user_id,
        request_id=request_id,
        rule_name=rule_name,
        hosting_metadata=metadata.get("hosting"),
    )
    if result.allowed:
        return CommandGuardDecision.allow()
    if result.fixed:
        return _block_fixed(result.reason)
    return CommandGuardDecision.block(
        _blocked_message(result.failures),
        reason=result.reason,
    )


def register_game_access_guard() -> None:
    """由游戏组合根注册玩家状态与空间路由守卫。"""

    from .space_guard import _space_guard

    register_command_guard(
        GAME_GUARD_NAME, game_access_guard, priority=GAME_GUARD_PRIORITY
    )
    register_command_guard(SPACE_GUARD_NAME, _space_guard, priority=100)


def unregister_game_access_guard() -> None:
    """随游戏微服务关闭移除守卫。"""

    unregister_command_guard(SPACE_GUARD_NAME)
    unregister_command_guard(GAME_GUARD_NAME)


def _block_fixed(reason: str) -> CommandGuardDecision:
    return CommandGuardDecision.block(_blocked_message(fixed=reason), reason=reason)


def _failure_values(failure: StateGuardFailure, *, first: bool) -> dict[str, object]:
    kind = failure.kind
    return {
        "有前项": not first,
        "已建档": kind is StateGuardFailureKind.CHARACTER_EXISTS,
        "状态不符": kind is StateGuardFailureKind.STATE,
        "状态槽或资源": markdown_literal(failure.name),
        "当前状态": markdown_literal(failure.current_state),
        "可用状态": [
            {"名称": markdown_literal(name), "有前项": index > 0}
            for index, name in enumerate(failure.allowed_states)
        ],
        "活动中": kind is StateGuardFailureKind.ACTIVITY,
        "活动": markdown_literal(failure.activity),
        "进度命令": markdown_literal(failure.progress_command),
        "跟随领队": failure.following,
        "带领同行": failure.leading,
        "血气耗尽": kind is StateGuardFailureKind.LIFE,
        "资源不足": kind is StateGuardFailureKind.RESOURCE,
    }


def _blocked_message(
    failures: tuple[StateGuardFailure, ...] = (), *, fixed: str = "",
) -> RawImage | RawMedia | RawText | RenderedTemplate:
    if failures and failures[0].kind is StateGuardFailureKind.CHARACTER_MISSING:
        return load_branch("守卫-未建档").render_message()
    return load_branch("守卫-状态拒绝").render_message(
        {
            "缺少规则": fixed == "缺少规则",
            "检查失败": fixed == "检查失败",
            "托管限制": fixed == "托管限制",
            "失败列表有值": bool(failures),
            "失败列表": [
                _failure_values(failure, first=index == 0)
                for index, failure in enumerate(failures)
            ],
        },
    )


__all__ = [
    "GAME_GUARD_NAME",
    "GAME_GUARD_PRIORITY",
    "game_access_guard",
    "is_hosting",
    "register_game_access_guard",
    "unregister_game_access_guard",
]
