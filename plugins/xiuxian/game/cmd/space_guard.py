"""命令执行前的芥子空间路由守卫。"""

from __future__ import annotations

from launch import logger
from launch.adapter.command_guard import (
    CommandGuardContext,
    CommandGuardDecision,
)
from plugins.xiuxian.game.core.location import LocationMissingError
from plugins.xiuxian.game.features.jiezhi import JiezhiError
from plugins.xiuxian.game.md_branch import load_branch
from plugins.xiuxian.game.paths import current as current_game_paths

from .宗门 import space_reply


_SECT_MANAGEMENT = frozenset({
    "创建", "邀请", "拒绝", "逐出", "任命长老", "罢免长老", "转让", "解散",
})


def _block(branch: str, values: dict[str, bool] | None = None) -> CommandGuardDecision:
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

    user = context.game_user_id
    request_id = context.message_context.request_id
    try:
        services = current_game_services()
        if request_id and await services.core.database.committed_transaction(user, request_id) is not None:
            # 原请求由业务入口核验意图，空间路由不触发新的移动。
            return CommandGuardDecision.allow()

        feature = services.features.jiezhi
        current = await feature.current(user)
        if policy == "地表":
            if current.space_type != "地表":
                return _block("守卫-空间非地表")
            return CommandGuardDecision.allow()

        management = str(context.message or "").strip().split(maxsplit=1)
        if policy == "宗门根" and management and management[0] in _SECT_MANAGEMENT:
            return CommandGuardDecision.allow()
        if current.space_type != "地表":
            if not await feature.in_own_space(user):
                return _block("守卫-空间非本宗")
            return CommandGuardDecision.allow()

        await feature.enter(user, f"{request_id}:space")
    except LocationMissingError:
        return _block("存档-位置缺失")
    except JiezhiError as exc:
        if policy == "宗门根" and exc.code in {"未入宗门", "无空间"}:
            return CommandGuardDecision.allow()
        return _block("守卫-空间进入失败", space_reply.failure_values(exc))
    except Exception:
        logger.exception("宗门空间路由失败，账号={}，请求={}，策略={}", user, request_id, policy)
        return _block("守卫-空间进入失败", space_reply.failure_values())
    return CommandGuardDecision.allow()
