"""道侣列表、交谈、赠礼、邀约和暂别命令。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.daolv_jiejiao import CompanionFailure, CompanionInteractionError

from ...command import GameCommand
from . import md_reply
from ...actions import action_calls
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.fullmatch(
    cmd="道侣",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "关系",
            "usage": ("道侣",),
            "order": 10,
        
            "text": "只查看,不会改变关系或同行状态"},
    },
)
async def companion_roster(game_user_id: str) -> None:
    feature = current_game_services().features.daolv_jiejiao
    try:
        views = await feature.roster(game_user_id)
    except (CompanionFailure, CompanionInteractionError, ValueError) as exc:
        await send_player_markdown(md_reply.error_values(exc), exit_key="道侣-失败")
        return
    await send_player_markdown(
        {**md_reply.roster_values(views), "道侣名册": md_reply.roster_actions(views)},
        exit_key="道侣-名册",
    )


@GameCommand.command(
    cmd="交谈",
    metadata={
        "scope": "通用",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "关系",
            "usage": ("交谈 李洛克", "交谈 编号或名称"),
            "order": 20,
        
            "text": "只读交谈,不增加好感"},
    },
)
async def converse_companion(game_user_id: str, message: str) -> None:
    services = current_game_services()
    feature = services.features.daolv_jiejiao
    try:
        result = await feature.converse_from_text(game_user_id, message)
        actions = feature.actions("交谈", result.view)
        await send_player_markdown(
            md_reply.conversation_values(result),
            exit_key="交谈-成功",
            calls=action_calls(actions),
            use_exit_fallback=True,
        )
    except (CompanionFailure, CompanionInteractionError) as exc:
        await send_player_markdown(md_reply.error_values(exc), exit_key="交谈-失败")


@GameCommand.command(
    cmd="赠予",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "关系",
            "usage": (
                "赠予 500001 01200063 3",
                "赠予 道侣 <品级><灵植> [数量]",
            ),
            "order": 30,
        
            "text": "消耗灵植并增加好感,首次圆满时发放一次回礼"},
    },
)
async def gift_companion(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    services = current_game_services()
    feature = services.features.daolv_jiejiao
    try:
        result = await feature.gift_from_text(
            game_user_id, message_context.request_id, message
        )
        actions = feature.actions("赠礼", result.view)
        await send_player_markdown(
            md_reply.gift_values(result, invitation_affection=services.core.companion.rules().invitation_affection),
            exit_key="赠予-成功",
            calls=action_calls(actions),
            use_exit_fallback=True,
        )
    except (CompanionFailure, CompanionInteractionError, ValueError) as exc:
        await send_player_markdown(md_reply.error_values(exc), exit_key="赠予-失败")


@GameCommand.command(
    cmd="邀约",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "关系",
            "usage": ("邀约 李洛克", "邀约 编号或名称"),
            "order": 40,
        
            "text": "占用唯一同行道侣位,首次邀约会固定个人资质与实力波动"},
    },
)
async def invite_companion(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    services = current_game_services()
    feature = services.features.daolv_jiejiao
    try:
        result = await feature.invite_from_text(
            game_user_id, message_context.request_id, message
        )
        actions = feature.actions("邀约", result.view)
        await send_player_markdown(
            md_reply.invitation_values(result),
            exit_key="邀约-成功",
            calls=action_calls(actions),
            use_exit_fallback=True,
        )
    except (CompanionFailure, CompanionInteractionError, ValueError) as exc:
        await send_player_markdown(md_reply.error_values(exc), exit_key="邀约-失败")


@GameCommand.command(
    cmd="暂别",
    metadata={
        "scope": "通用",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "关系",
            "usage": ("暂别 李洛克", "暂别 编号或名称"),
            "order": 50,
        
            "text": "清除同行位,保留好感, 赠礼历史与个人实例"},
    },
)
async def farewell_companion(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    services = current_game_services()
    feature = services.features.daolv_jiejiao
    try:
        result = await feature.farewell_from_text(
            game_user_id, message_context.request_id, message
        )
        actions = feature.farewell_actions(result.definition.companion_id)
        await send_player_markdown(
            md_reply.farewell_values(result),
            exit_key="暂别-成功",
            calls=action_calls(actions),
            use_exit_fallback=True,
        )
    except (CompanionFailure, CompanionInteractionError, ValueError) as exc:
        await send_player_markdown(md_reply.error_values(exc), exit_key="暂别-失败")


__all__ = []
