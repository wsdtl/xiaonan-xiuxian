"""灵田：本宗芥子空间的灵植生产地点。"""

from __future__ import annotations

from ...command import GameCommand
from .. import production_common
from .site import router  # noqa: F401 - 供包级路由发现
from launch.adapter import MessageContext


@GameCommand.command(
    cmd="灵田",
    metadata={
        "scope": "专属",
        "guard_rule": "已创建",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "usage": (
                "灵田",
                "灵田 开启",
                "灵田 收取",
                "灵田 选地形",
                "灵田 选地形 地形名",
                "灵田 清地形",
            ),
            "order": 83,
        
            "text": "只有宗主可以查看, 开启, 收取与选地形;选定地形后只产该地形的灵植,收取时按完整生产轮次直接发给宗主"},
    },
)
async def lingtian(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    await production_common.dispatch(
        command="灵田",
        game_user_id=game_user_id,
        query=str(message or "").strip(),
        request_id=message_context.request_id,
    )


__all__ = []
