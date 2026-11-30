"""采药：采药与结束采药两条命令。"""

from __future__ import annotations

from ...command import GameCommand
from launch.adapter import MessageContext
from . import gathering

#: 主动触发的开场表情：占位图，换图只改这一个路径。
STICKER = "static/images/active/采药.png"

_BINDING = gathering.GatheringCommandBinding(
    kind="采药",
    feature_attr="caiyao",
    sticker=STICKER,
)


@GameCommand.fullmatch(
    cmd="采药",
    metadata={
        "hosting": {"activity": "采药", "phase": "start"},
        "scope": "通用",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("采药",),
            "order": 36,
        
            "text": "空闲时开始采药;进行中查看进度;已结算后再次开始新采药"},
    },
)
async def herb_root(game_user_id: str, message_context: MessageContext) -> None:
    await gathering.render(_BINDING, game_user_id, message_context, exiting=False)


@GameCommand.fullmatch(
    cmd=("结束采药", "采药结束"),
    metadata={
        "hosting": {"activity": "采药", "phase": "end"},
        "scope": "通用",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("结束采药",),
            "order": 37,
        
            "text": "立即结算当前进行中的采药;已结束后不重放旧总结"},
    },
)
async def herb_end(game_user_id: str, message_context: MessageContext) -> None:
    await gathering.render(_BINDING, game_user_id, message_context, exiting=True)


__all__ = []
