"""本宗芥子空间的演阵台。"""

from launch.adapter import MessageContext

from ...command import GameCommand
from .. import refining_reply
from .site import router  # noqa: F401 - 供包级路由发现


@GameCommand.command(
    cmd="演阵台",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "space": "宗门",
        "help": {
            "category": "宗门",
            "usage": (
                "演阵台",
                "演阵台 1",
                "演阵台 黄品叠翠盘根阵",
                "演阵台 圣品叠翠盘根阵 100 200 300",
            ),
            "order": 76,
        
            "text": "按次消耗个人灵石;黄玄地天按固定配方,圣品三相投入为总数(最低 兽宝28/灵矿56/灵植42)且无上限;成品入万珍殿并记贡献"},
    },
)
async def yanzhantai(game_user_id: str, message: str, message_context: MessageContext) -> None:
    await refining_reply.render("炼阵", "演阵台", game_user_id, message, message_context)


__all__ = []
