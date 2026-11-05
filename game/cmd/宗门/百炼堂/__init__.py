"""百炼堂：本宗芥子空间的炼器地点。"""

from __future__ import annotations

from ...command import GameCommand
from .. import refining_common
from launch.adapter import MessageContext
from typing import Any


@GameCommand.command(
    cmd="百炼堂",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "summary": "在百炼堂炼制武器器律（本宗芥子空间）",
            "usage": ("百炼堂", "百炼堂 灵器", "百炼堂 玄品无归劫锋"),
            "side_effect": "按次消耗个人灵石；材料取自个人纳戒；成品入万珍殿，按实付记宗门贡献",
            "order": 74,
        },
    },
)
async def bailiantang(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    await refining_common.dispatch(
        "炼器",
        game_user_id,
        str(message or "").strip(),
        message_context.request_id,
        manager,
    )


__all__ = []
