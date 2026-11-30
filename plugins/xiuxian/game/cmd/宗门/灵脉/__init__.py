"""灵脉：本宗芥子空间的灵石/灵矿生产地点。"""

from __future__ import annotations

from ...command import GameCommand
from .. import production_common
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="灵脉",
    metadata={
        "scope": "专属",
        "guard_rule": "已创建",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "usage": (
                "灵脉",
                "灵脉 开启",
                "灵脉 收取",
                "灵脉 选地形 地形名",
                "灵脉 清地形",
            ),
            "order": 84,
        
            "text": "只有宗主可以查看, 开启, 收取与选地形;收取时按完整生产轮次把灵石与灵矿直接发给宗主"},
    },
)
async def lingmai(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    await production_common.dispatch(
        command="灵脉",
        game_user_id=game_user_id,
        query=str(message or "").strip(),
        request_id=message_context.request_id,
    )


__all__ = []
