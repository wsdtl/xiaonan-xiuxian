"""本宗芥子空间的丹鼎阁。"""

from launch.adapter import MessageContext

from ...command import GameCommand
from .. import refining_reply


@GameCommand.command(
    cmd="丹鼎阁",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "usage": ("丹鼎阁", "丹鼎阁 恢复丹", "丹鼎阁 黄品清心散"),
            "order": 75,
        
            "text": "按次消耗个人灵石;材料取自个人纳戒;成品入万珍殿,按实付记宗门贡献"},
    },
)
async def dandingge(game_user_id: str, message: str, message_context: MessageContext) -> None:
    await refining_reply.render("炼丹", "丹鼎阁", game_user_id, message, message_context)


__all__ = []
