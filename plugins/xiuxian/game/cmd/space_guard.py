"""命令执行前的芥子空间路由守卫。"""

from __future__ import annotations

from launch.adapter.command_guard import (
    CommandGuardContext,
    CommandGuardDecision,
)
from plugins.xiuxian.game.md_branch import load_branch
from plugins.xiuxian.game.paths import current as current_game_paths

from .宗门 import space_reply


_DENIAL_BRANCHES = {
    "not_surface": "守卫-空间非地表",
    "not_own_space": "守卫-空间非本宗",
    "missing_location": "存档-位置缺失",
    "enter_failed": "守卫-空间进入失败",
}


def _block(branch: str, values: dict[str, object] | None = None) -> CommandGuardDecision:
    return CommandGuardDecision.block(
        load_branch(branch).render_message(values),
        reason="space_route",
    )


async def _space_guard(context: CommandGuardContext) -> CommandGuardDecision:
    metadata = context.command_metadata
    plugin = current_game_paths().plugin
    if metadata.get("plugin") != plugin:
        return CommandGuardDecision.allow()
    policy = str(metadata.get("space") or "任意")
    if policy == "任意":
        return CommandGuardDecision.allow()
    if policy not in {"地表", "宗门", "宗门根"}:
        return _block("守卫-空间策略未知")

    from plugins.xiuxian.game.app import current_game_services

    feature = current_game_services().features.jiezhi
    words = str(context.message or "").split(maxsplit=1)
    denial = await feature.authorize_command_space(
        context.game_user_id, context.message_context.request_id,
        policy=policy, operation=words[0] if words else "",
    )
    if denial is None:
        return CommandGuardDecision.allow()
    values = space_reply.failure_values(denial.error) if denial.reason == "enter_failed" else None
    return _block(_DENIAL_BRANCHES[denial.reason], values)
