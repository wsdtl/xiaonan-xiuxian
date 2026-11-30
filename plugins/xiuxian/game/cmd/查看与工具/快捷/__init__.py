"""快捷查看：只取一件事的摘要，不拉全表。"""

from __future__ import annotations

from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.location import LocationMissingError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown


@GameCommand.fullmatch(
    cmd="灵石",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("灵石",),
            "order": 6,
        
            "text": "只读查询,不消耗或改变任何资产"},
    },
)
async def show_spirit_stone(game_user_id: str) -> None:
    feature = current_game_services().features.najie
    view = await feature.spirit_stone(game_user_id)
    await send_player_markdown(
        {
            "黄品当量": view.total_units,
            "品级列表": [
                {
                    "品级": markdown_literal(grade.grade_name),
                    "数量": grade.quantity,
                    "黄品当量": grade.units,
                }
                for grade in view.grades
            ],
        },
        exit_key="灵石-查询",
    )


@GameCommand.fullmatch(
    cmd="状态",
    metadata={
        "scope": "通用",
        "guard_rule": "已创建",
        "help": {
            "category": "查看与工具",
            "usage": ("状态",),
            "order": 7,
        
            "text": "只读查询,不改变任何状态"},
    },
)
async def show_status(game_user_id: str) -> None:
    feature = current_game_services().features.weizhi
    try:
        view = await feature.status_summary(game_user_id)
    except LocationMissingError:
        await send_player_markdown({}, exit_key="存档-位置缺失")
        return
    x, y = view.xy
    await send_player_markdown(
        {
            "地点名称": markdown_literal(view.place_name),
            "地表": view.space_type == "地表",
            "地形": markdown_literal(view.terrain),
            "横坐标": x,
            "纵坐标": y,
            "空间名称": markdown_literal(view.space_name),
            "空间类型": markdown_literal(view.space_type),
            "状态列表": [
                {"名称": markdown_literal(name), "有前项": index > 0}
                for index, name in enumerate(view.states)
            ],
        },
        exit_key="状态-查询",
    )
