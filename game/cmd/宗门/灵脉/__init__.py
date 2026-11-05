"""灵脉：本宗芥子空间的灵石/灵矿生产地点。"""

from __future__ import annotations

from ...command import GameCommand
from .. import production_common
from launch.adapter import MessageContext
from typing import Any


@GameCommand.command(
    cmd="灵脉",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "summary": "查看或收取本宗灵脉的随机灵石与灵矿（本宗芥子空间）",
            "usage": (
                "灵脉",
                "灵脉 开启",
                "灵脉 收取",
                "灵脉 选地形 地形名",
                "灵脉 清地形",
            ),
            "side_effect": "只有宗主可以查看、开启、收取与选地形；收取时按完整生产轮次把灵石与灵矿直接发给宗主",
            "order": 84,
        },
    },
)
async def lingmai(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    await production_common.dispatch(
        "灵脉",
        game_user_id,
        str(message or "").strip(),
        message_context.request_id,
        manager,
    )


__all__ = []
