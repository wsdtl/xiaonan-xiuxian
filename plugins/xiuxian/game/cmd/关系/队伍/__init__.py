"""玩家队伍命令。"""

from __future__ import annotations


from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.duiwu import TeamFeatureError

from ...actions import action_calls
from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from . import md_reply


@GameCommand.command(
    cmd=("队伍", "组队"),
    metadata={
        "scope": "通用",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "关系",
            "usage": (
                "队伍",
                "队伍 邀请 角色名或编号",
                "队伍 接受",
                "队伍 拒绝",
                "队伍 离开",
                "队伍 请离 角色名或编号",
                "队伍 移交 角色名或编号",
                "队伍 解散",
            ),
            "order": 35,
        
            "text": "队伍成员将由队长带领行路和探险;队伍上限 3 人,邀请不限地区, 600 秒内有效;接受前检查行路可达性,成功后移动到队长处并入队,无法抵达则失败;活动或托管期间冻结成员变更"},
    },
)
async def team_command(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.duiwu
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
    except TeamFeatureError as exc:
        await send_player_markdown(
            md_reply.failure_values(exc),
            exit_key="队伍-失败",
        )
        return
    if entry.kind == "format":
        await send_player_markdown({}, exit_key="队伍-格式错误")
    elif entry.kind == "page" and entry.page is not None:
        await send_player_markdown(
            md_reply.page_values(entry.page),
            exit_key="队伍-页面",
            calls=action_calls(feature.page_actions(entry.page)),
        )
    elif entry.kind == "operation" and entry.operation is not None:
        await send_player_markdown(
            md_reply.operation_values(entry.operation),
            exit_key="队伍-操作",
        )


__all__ = []
