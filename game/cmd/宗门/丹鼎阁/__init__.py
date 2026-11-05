"""丹鼎阁：本宗芥子空间的炼丹地点。"""

from __future__ import annotations

from ...command import GameCommand
from .. import refining_common
from launch.adapter import MessageContext
from typing import Any


@GameCommand.command(
    cmd="丹鼎阁",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "summary": "在丹鼎阁炼制丹药（本宗芥子空间）",
            "usage": ("丹鼎阁", "丹鼎阁 恢复丹", "丹鼎阁 黄品聚气丹"),
            "side_effect": "按次消耗个人灵石；材料取自个人纳戒；成品入万珍殿，按实付记宗门贡献",
            "order": 75,
        },
    },
)
async def dandingge(
    game_user_id: str, message: str, message_context: MessageContext, manager: Any
) -> None:
    await refining_common.dispatch(
        "炼丹",
        game_user_id,
        str(message or "").strip(),
        message_context.request_id,
        manager,
    )


__all__ = []
