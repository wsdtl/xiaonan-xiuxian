"""游戏命令的玩家状态守卫。"""

from __future__ import annotations

from launch import C, logger

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.player_state import StateGuardFailure, StateGuardFailureKind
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


def _hosting_from_snapshot(snapshot: object) -> bool:
    """快照里「控制」槽为「托管中」即为托管；没有快照按非托管。

    畸形快照照常抛 KeyError / AttributeError：准入守卫靠外层异常路径失败即拒绝，
    需要「读不到按非托管」的调用方用 is_hosting。
    """

    if snapshot is None:
        return False
    return snapshot.states["控制"].name == "托管中"


async def is_hosting(game_user_id: str) -> bool:
    """读玩家状态快照判断是否托管中；读不到状态按非托管。"""

    try:
        snapshot = await current_game_services().core.player_state.current(game_user_id)
    except Exception:  # noqa: BLE001 - 读不到状态就按非托管处理
        return False
    try:
        return _hosting_from_snapshot(snapshot)
    except (KeyError, AttributeError):
        return False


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
    if rule_name != "始终可用" and request_id:
        try:
            committed = await services.core.database.committed_transaction(game_user_id, request_id)
        except Exception as error:
            logger.opt(exception=error).warning("读取原请求事实失败,拒绝执行")
            return _block_fixed("检查失败")
        if committed is not None:
            # 只跳过当前准入；业务入口仍须核验原操作、目标和参数，不能重新执行。
            return CommandGuardDecision.allow()
    hosting_metadata = metadata.get("hosting")
    snapshot = None
    if isinstance(hosting_metadata, dict):
        try:
            snapshot = await services.core.player_state.current(game_user_id)
        except Exception as error:
            logger.opt(colors=True, exception=error).warning(
                C.warn("读取玩家状态失败,跳过托管检查") + f" user_id={game_user_id}"
            )
    try:
        if isinstance(hosting_metadata, dict) and _hosting_from_snapshot(snapshot):
            phase = str(hosting_metadata.get("phase") or "")
            activity = str(hosting_metadata.get("activity") or "")
            allowed = await services.core.hosting.authorize_execution(
                game_user_id=game_user_id,
                request_id=context.message_context.request_id,
                activity=activity,
                phase=phase,
            )
            # 托管计划自己发起的步骤放行；玩家手动发“开始/进度”命令时，
            # 只有当前行为已经在该活动里才允许——那是查进度，不是另起一局。
            # 手动“结束”仍只允许计划发起，避免绕过托管提前结算。
            viewing = (
                phase == "start"
                and services.core.hosting.matches_activity_state(
                    activity, snapshot.states["行为"].state_id
                )
            )
            if allowed or viewing:
                return CommandGuardDecision.allow()
            return _block_fixed("托管限制")
        result = await services.core.player_state.authorize(game_user_id, rule_name)
    except Exception as error:  # noqa: BLE001 - guard failures must fail closed
        # 失败即拒绝是对的，但不能像以前那样把异常吞掉：库里一旦读不出状态，服务端
        # 日志里必须留下原文，否则只能看到一句「请稍后重试」而查不到真正原因。
        logger.opt(colors=True, exception=error).warning(
            C.warn("状态守卫失败,按失败即拒绝处理")
            + f" user_id={game_user_id } rule={rule_name }"
        )
        return _block_fixed("检查失败")
    if result.allowed:
        return CommandGuardDecision.allow()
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
