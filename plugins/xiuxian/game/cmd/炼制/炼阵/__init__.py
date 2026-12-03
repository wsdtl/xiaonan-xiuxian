"""炼阵：总览、只读目录与直接炼阵。"""

from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.lianzhen import FormationCraftFeatureError, FormationEntry

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from ...actions import pagination_actions
from .. import send_craft_error
from . import reply


async def _send_entry(entry: FormationEntry) -> None:
    if entry.overview is not None:
        page = entry.overview
        await send_player_markdown(
            reply.overview_values(page),
            exit_key="炼阵-总览",
            actions=pagination_actions("formation", "炼阵目录", page.page, page.page_count),
        )
    elif entry.preview is not None:
        await send_player_markdown(
            reply.preview_values(entry.preview, spirit_stone_unit=entry.spirit_stone_unit),
            exit_key="炼阵-预览",
        )
    elif entry.result is not None:
        await send_player_markdown(reply.completed_values(entry.result), exit_key="炼阵-成阵")
    else:
        raise RuntimeError("炼阵入口缺少回执结果")


@GameCommand.command(
    cmd="炼阵",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "炼制",
            "usage": ("炼阵", "炼阵 黄品叠翠盘根阵", "炼阵 圣品叠翠盘根阵 100 200 300"),
            "order": 65,

            "text": "写完整阵法且三相材料足时消耗材料并收入阵藏;缺材料只回预览"},
    },
)
async def formation_root(game_user_id: str, message: str, message_context: MessageContext) -> None:
    feature = current_game_services().features.lianzhen
    try:
        entry = await feature.enter(game_user_id, message_context.request_id, message)
    except (FormationCraftFeatureError, ValueError) as exc:
        await send_craft_error(exc, command="炼阵")
        return
    await _send_entry(entry)


@GameCommand.command(
    cmd="炼阵目录",
    metadata={
        "scope": "专属",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "炼制",
            "usage": ("炼阵目录", "炼阵目录 2", "炼阵目录 黄品叠翠盘根阵"),
            "order": 66,

            "text": "目录列表只读;单条详情才查这一条的三相材料,不直接消耗"},
    },
)
async def formation_catalog(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.lianzhen
    try:
        entry = await feature.enter_catalog(game_user_id, message)
    except (FormationCraftFeatureError, ValueError) as exc:
        await send_craft_error(exc, command="炼阵目录")
        return
    await _send_entry(entry)


__all__ = []
