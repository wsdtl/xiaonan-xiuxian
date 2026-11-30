"""宗门洞天专属万珍殿命令。"""

from __future__ import annotations

from launch import logger
from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.presentation import ItemRefError
from plugins.xiuxian.game.features.zongmen_wanzhen import (
    SectAssetFailure, WanzhenFailure, WanzhenFeatureError, WanzhenUnknown,
)

from ...actions import dungeon_page_actions
from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from . import reply
from .site import router


@GameCommand.command(
    cmd="万珍殿",
    metadata={
        "scope": "专属",
        "guard_rule": "已创建",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "usage": (
                "万珍殿",
                "万珍殿 丹药",
                "万珍殿 阵法 2",
                "万珍殿 捐入 丹药 01100005 3",
                "万珍殿 发放 角色名 01100005",
                "万珍殿 领取 阵法名",
            ),
            "order": 82,

            "text": "查看只读;捐入扣个人成品, 发放/领取扣宗门成品,均记入同一事务;发放与领取仅宗主/长老"},
    },
)
async def show_wanzhen(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.zongmen_wanzhen
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
    except (SectAssetFailure, WanzhenFailure, WanzhenFeatureError, ItemRefError) as exc:
        if isinstance(exc, WanzhenUnknown) or not isinstance(exc, (SectAssetFailure, WanzhenFailure)):
            logger.exception("万珍殿操作失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(reply.failure_values(exc), exit_key="万珍殿-失败")
        return
    if entry.page is not None:
        values = reply.page_values(entry.page)
        values["万珍殿分页"] = dungeon_page_actions(feature.page_actions(entry.page))
        await send_player_markdown(
            values,
            exit_key="万珍殿-页面",
            use_exit_fallback=True,
        )
    elif entry.transfer is not None:
        await send_player_markdown(reply.transferred_values(entry.transfer), exit_key="万珍殿-流转")


__all__ = ["router"]
