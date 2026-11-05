"""命令执行前的芥子空间路由守卫。"""

from __future__ import annotations

from launch.adapter.command_guard import (
    CommandGuardContext,
    CommandGuardDecision,
    register_command_guard,
)
from message import M


def _block(message: str) -> CommandGuardDecision:
    return CommandGuardDecision.block(
        M.document().section("芥子空间", icon="game.pin").line(message).build(),
        reason="space_route",
    )


async def _space_guard(context: CommandGuardContext) -> CommandGuardDecision:
    policy = str(context.command_metadata.get("space") or "任意")
    if policy == "任意":
        return CommandGuardDecision.allow()
    from game.app import current_game_services

    feature = current_game_services().features.jiezhi
    current = await feature.current(context.game_user_id)
    if policy == "地表":
        if current.space_type != "地表":
            return _block("此处是芥子空间，地点功能不可用。")
        return CommandGuardDecision.allow()
    if policy == "宗门":
        if current.space_type == "地表":
            try:
                await feature.enter(
                    context.game_user_id,
                    f"{context .message_context .request_id }:space",
                )
            except Exception as exc:
                try:
                    message = feature.error(str(exc))
                except Exception:
                    message = str(exc)
                return _block(message)
            return CommandGuardDecision.allow()
        if not await feature.in_own_space(context.game_user_id):
            return _block("只有在本宗芥子空间才能使用该宗门功能。")
        return CommandGuardDecision.allow()
    if policy == "宗门根":
        management = str(context.message or "").strip().split()
        if management and management[0] in {
            "创建",
            "邀请",
            "拒绝",
            "逐出",
            "任命长老",
            "罢免长老",
            "转让",
            "解散",
        }:
            return CommandGuardDecision.allow()
        if current.space_type == "地表":
            try:
                await feature.enter(
                    context.game_user_id,
                    f"{context .message_context .request_id }:space",
                )
            except Exception as exc:
                if str(exc) in {"未入宗门", "无空间"}:
                    return CommandGuardDecision.allow()
                try:
                    message = feature.error(str(exc))
                except Exception:
                    message = str(exc)
                return _block(message)
        elif not await feature.in_own_space(context.game_user_id):
            return _block("只有在本宗芥子空间才能使用该宗门功能。")
        return CommandGuardDecision.allow()
    return _block("未知的芥子空间路由策略。")


register_command_guard("芥子空间", _space_guard, priority=100)
