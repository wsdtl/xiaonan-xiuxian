"""纳戒分类与分页入口。"""

from __future__ import annotations

from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.najie import NajieQueryError, NajieStateError

from ...command import GameCommand
from .md_reply import failure_values, home_values, page_actions, page_values
from ...message_dispatch import send_player_markdown


@GameCommand.command(
    cmd="纳戒",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("纳戒", "纳戒 分类", "纳戒 分类 页码"),
            "order": 5,
        
            "text": "只读查询,不消耗, 装配或改变任何玩家资产"},
    },
)
async def show_najie(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.najie
    try:
        entry = await feature.enter_query(game_user_id, message)
        if entry.kind == "home" and entry.home is not None:
            await send_player_markdown(home_values(entry.home), exit_key="纳戒")
        elif entry.kind == "page" and entry.page is not None:
            await send_player_markdown(
                page_values(entry.page),
                exit_key="纳戒-分页",
                actions=page_actions(entry.page),
            )
        else:
            raise NajieStateError("纳戒查询结果无效")
    except (NajieQueryError, NajieStateError) as exc:
        await send_player_markdown(
            failure_values(exc), exit_key="纳戒-失败",
        )


__all__ = []
