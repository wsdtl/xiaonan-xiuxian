"""战报通用命令：查看我的最近未过期战报（页面仍由 .site 提供 router）。"""

from __future__ import annotations


from plugins.xiuxian.game.app import current_game_services

from ...command import GameCommand
from . import md_reply
from .site import router
from ...message_dispatch import send_player_markdown


@GameCommand.command(
    cmd="战报",
    metadata={
        "scope": "通用",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "战斗",
            "usage": ("战报",),
            "order": 10,
        
            "text": "只查看,不会改变任何状态"},
    },
)
async def show_my_reports_page(game_user_id: str) -> None:
    feature = current_game_services().features.zhanbao
    sections = await feature.my_report_sections(game_user_id)
    await send_player_markdown(
        md_reply.report_values(sections, section_limit=feature.section_limit),
        exit_key="战报-列表",
    )


__all__ = ["router"]
