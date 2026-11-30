"""宗门洞天专属藏经阁命令。"""

from __future__ import annotations

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zongmen_cangjing import CangjingFeatureError

from ...command import GameCommand
from . import reply
from ...actions import dungeon_page_actions
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="藏经阁",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "usage": (
                "藏经阁",
                "藏经阁 2",
                "藏经阁 借阅 五朵金花功法",
                "藏经阁 借阅 五朵金花功法 1",
            ),
            "order": 85,
            "text": "只读查阅;借阅替换人物指定功法槽,离开洞天后仍生效,离宗时恢复原功法",
        },
    },
)
async def cangjing(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.zongmen_cangjing
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
    except CangjingFeatureError as exc:
        from plugins.xiuxian.game.features.zongmen_cangjing import LibraryFailure, LibraryUnknown

        failure = exc if isinstance(exc, LibraryFailure) else LibraryUnknown()
        if isinstance(failure, LibraryUnknown):
            logger.exception("藏经阁操作失败: 用户 {} 请求 {}", game_user_id, message_context.request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="藏经阁-失败",
        )
        return
    if entry.page is not None:
        await send_player_markdown(
            {**reply.page_values(entry.page), "藏经阁分页": dungeon_page_actions(feature.page_actions(entry.page))},
            exit_key="藏经阁-页面", use_exit_fallback=True,
        )
    elif entry.technique is not None:
        await send_player_markdown(
            {**reply.technique_values(entry.technique), "借阅槽位": reply.borrow_actions(entry.technique.content_id, entry.slots)},
            exit_key="藏经阁-候选",
        )
    elif entry.borrowed is not None:
        await send_player_markdown(reply.borrowed_values(entry.borrowed), exit_key="藏经阁-成功")


__all__ = []
