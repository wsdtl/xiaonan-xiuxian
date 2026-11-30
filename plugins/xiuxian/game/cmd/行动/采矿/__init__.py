"""采矿：采矿/挖矿与结束两条命令；编排复用采药的采集命令实现。"""

from __future__ import annotations

from ...command import GameCommand
from launch.adapter import MessageContext
from ..采药 import gathering

#: 主动触发的开场表情：占位图，换图只改这一个路径。
STICKER = "static/images/active/采矿.png"

_BINDING = gathering.GatheringCommandBinding(
    kind="采矿",
    feature_attr="caikuang",
    sticker=STICKER,
)


@GameCommand.fullmatch(
    cmd=("采矿", "挖矿"),
    metadata={
        "hosting": {"activity": "采矿", "phase": "start"},
        "scope": "通用",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("采矿",),
            "order": 38,
        
            "text": "空闲时开始采矿;进行中查看进度;已结算后再次开始新采矿"},
    },
)
async def ore_root(game_user_id: str, message_context: MessageContext) -> None:
    await gathering.render(_BINDING, game_user_id, message_context, exiting=False)


@GameCommand.fullmatch(
    cmd=("结束采矿", "采矿结束"),
    metadata={
        "hosting": {"activity": "采矿", "phase": "end"},
        "scope": "通用",
        "guard_rule": "已创建",
        "space": "地表",
        "help": {
            "category": "行动",
            "usage": ("结束采矿",),
            "order": 39,
        
            "text": "立即结算当前进行中的采矿;已结束后不重放旧总结"},
    },
)
async def ore_end(game_user_id: str, message_context: MessageContext) -> None:
    await gathering.render(_BINDING, game_user_id, message_context, exiting=True)


__all__ = []
