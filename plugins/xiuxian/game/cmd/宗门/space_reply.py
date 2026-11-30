"""芥子空间回执与宗门广场的 Markdown 字段。"""

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.jiezhi import SpaceAction

from ..actions import navigation_button_label
from plugins.xiuxian.game.features.jiezhi import JiezhiError, SpaceEntryResult, SpaceView


def plaza_values(view: SpaceView) -> dict[str, object]:
    return {
        "宗门": markdown_literal(view.sect_name),
        "建筑列表": [
            {
                "序号": index,
                "名称": markdown_literal(building.name),
                "命令": building.command,
            }
            for index, building in enumerate(view.buildings, start=1)
        ],
        "通用入口": [markdown_literal(name) for name in view.general_commands],
    }


def entered_values(result: SpaceEntryResult) -> dict[str, object]:
    return {
        "宗门": markdown_literal(result.sect_name),
        "地点": markdown_literal(result.place_name),
        "未进入人数": len(result.kicked),
    }
