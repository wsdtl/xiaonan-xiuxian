"""宗门同行命令。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zongmen_tongxing import SectFollowFeatureError

from ...command import GameCommand
from ...actions import action_calls
from .md_reply import failure_values, operation_values, page_values
from ...message_dispatch import send_player_markdown
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="宗门同行",
    metadata={
        "scope": "通用",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "宗门",
            "usage": (
                "宗门同行",
                "宗门同行 召集",
                "宗门同行 加入",
                "宗门同行 离开",
                "宗门同行 请离 角色名或编号",
                "宗门同行 解散",
            ),
            "order": 37,
        
            "text": "同行成员随宗主共同去, 探险, 闭关, 采药和采矿;加入要求宗主已召集, 与宗主同处, 本人不在队伍中,同行上限 15 人"},
    },
)
async def sect_follow_command(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.zongmen_tongxing
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
    except SectFollowFeatureError as exc:
        await send_player_markdown(failure_values(exc), exit_key="宗门同行-失败")
        return
    if entry.kind == "format":
        await send_player_markdown({}, exit_key="宗门同行-格式错误")
    elif entry.kind == "page" and entry.page is not None:
        await send_player_markdown(
            page_values(entry.page),
            exit_key="宗门同行-页面",
            calls=action_calls(feature.page_actions(entry.page.page)),
            use_exit_fallback=True,
        )
    elif entry.kind == "result" and entry.result is not None:
        await send_player_markdown(
            operation_values(entry.result),
            exit_key="宗门同行-操作",
        )


__all__ = []
