"""炼丹：总览、只读目录与直接炼制。"""

from __future__ import annotations

from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.liandan import AlchemyEntry, AlchemyFeatureError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from ...actions import pagination_actions
from .. import send_craft_error
from .reply import completed_values, overview_values, preview_values, recipe_values


async def _send_entry(entry: AlchemyEntry, *, catalog: bool = False) -> None:
    if entry.overview is not None:
        await send_player_markdown(overview_values(entry.overview), exit_key="炼丹-总览")
    elif entry.recipes is not None:
        page = entry.recipes
        await send_player_markdown(
            recipe_values(page),
            exit_key="炼丹-目录",
            actions=pagination_actions("alchemy", f"炼丹目录 {page.category}", page.page, page.page_count),
        )
    elif entry.preview is not None:
        await send_player_markdown(
            preview_values(
                entry.preview, catalog=catalog, spirit_stone_unit=entry.spirit_stone_unit,
                minimum_grade_names=entry.minimum_grade_names,
            ),
            exit_key="炼丹-预览",
        )
    elif entry.result is not None:
        await send_player_markdown(completed_values(entry.result), exit_key="炼丹-成丹")
    else:
        raise RuntimeError("炼丹入口缺少回执结果")


@GameCommand.command(
    cmd="炼丹",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "炼制",
            "usage": ("炼丹", "炼丹 黄品清心散", "炼丹 黄品清心散 3"),
            "order": 63,

            "text": "写成品级和丹名且唯一, 材料足时消耗材料并成丹;缺材料或多解只回预览"},
    },
)
async def alchemy_root(
    game_user_id: str, message: str, message_context: MessageContext
) -> None:
    feature = current_game_services().features.liandan
    try:
        entry = await feature.enter_direct(game_user_id, message_context.request_id, message)
    except (ValueError, AlchemyFeatureError) as exc:
        await send_craft_error(exc, command="炼丹")
        return
    await _send_entry(entry)


@GameCommand.command(
    cmd="炼丹目录",
    metadata={
        "scope": "专属",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "炼制",
            "usage": (
                "炼丹目录",
                "炼丹目录 恢复丹",
                "炼丹目录 战丹 2",
                "炼丹目录 黄品清心散",
            ),
            "order": 64,

            "text": "目录列表只读;单条详情才查这一条的材料,不直接消耗"},
    },
)
async def alchemy_catalog(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.liandan
    try:
        entry = await feature.enter_catalog(game_user_id, message)
    except (ValueError, AlchemyFeatureError) as exc:
        await send_craft_error(exc, command="炼丹目录")
        return
    await _send_entry(entry, catalog=True)


__all__ = []
