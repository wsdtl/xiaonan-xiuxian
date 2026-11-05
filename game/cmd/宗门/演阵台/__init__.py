"""演阵台：本宗芥子空间的炼阵地点。"""

from __future__ import annotations

from ...command import GameCommand
from .. import refining_common
from .site import router  # noqa: F401 - 供包级路由发现
from launch.adapter import MessageContext
from typing import Any


@GameCommand.command(
    cmd="演阵台",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "summary": "在演阵台炼制一次性阵法（本宗芥子空间）",
            "usage": (
                "演阵台",
                "演阵台 1",
                "演阵台 黄品叠翠盘根阵",
                "演阵台 圣品叠翠盘根阵 100 200 300",
            ),
            "side_effect": "按次消耗个人灵石；黄玄地天按固定配方，圣品三相投入为总数（最低 28/56/42）且无上限；成品入万珍殿并记贡献",
            "order": 76,
        },
    },
)
async def yanzhantai(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    await refining_common.dispatch(
        "炼阵",
        game_user_id,
        str(message or "").strip(),
        message_context.request_id,
        manager,
    )


__all__ = []
