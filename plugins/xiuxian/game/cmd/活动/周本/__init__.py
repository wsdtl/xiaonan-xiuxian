"""查看与开启当前周本。"""
from __future__ import annotations

from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zhouben import WeeklyError

from ...battle_flow import run_active_battle
from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from . import reply

STICKER = "static/images/active/周本.png"


@GameCommand.command(
    cmd="周本",
    metadata={
        "scope": "通用", "guard_rule": "已创建",
        "help": {
            "category": "活动",
            "usage": ("周本", "周本 天灾", "周本 开启", "周本 开启 天灾"),
            "text": "查看当前周本与挑战阶级,或按当前行动组开启挑战.",
        },
    },
)
async def weekly(game_user_id: str, message: str, message_context: MessageContext) -> None:
    feature = current_game_services().features.zhouben
    request_id = message_context.request_id
    try:
        match message.split():
            case ["开启", tier]:
                await run_active_battle(
                    sticker=STICKER,
                    game_user_id=game_user_id,
                    exit_key="周本-结算",
                    action=lambda: feature.start(game_user_id, request_id, tier),
                    page=reply.settlement_values,
                    request_id=request_id,
                    target=message_context.reply_target,
                )
                return
            case []:
                values = reply.overview_values(feature.require_current())
                exit_key = "周本-本期"
            case ["开启"]:
                values = reply.opening_branch_values(feature.require_current())
                exit_key = "帮助-分支"
            case [tier]:
                values = reply.preview_values(await feature.preview(game_user_id, tier))
                exit_key = "周本-档位"
            case _:
                raise WeeklyError("用法:周本,周本 阶级,周本 开启 阶级.")
        await send_player_markdown(values, exit_key=exit_key, request_id=request_id)
    except WeeklyError as exc:
        await send_player_markdown(
            reply.failure_values(exc), exit_key="周本-失败", request_id=request_id,
        )


__all__ = []
