"""炼器：总览、只读目录与直接开炉。"""

from __future__ import annotations

from launch.adapter import MessageContext
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.lianqi import ForgingEntry, ForgingFeatureError

from ...command import GameCommand
from ...message_dispatch import send_player_markdown
from .. import send_craft_error
from . import reply


async def _send_entry(entry: ForgingEntry, *, catalog: bool = False) -> None:
    if entry.overview is not None:
        await send_player_markdown(reply.overview_values(entry.overview), exit_key="炼器-总览")
    elif entry.laws is not None:
        await send_player_markdown(reply.law_values(entry.laws), exit_key="炼器-器律")
    elif entry.preview is not None:
        await send_player_markdown(
            reply.preview_values(
                entry.preview, catalog=catalog, material_names=entry.material_names,
                spirit_stone_unit=entry.spirit_stone_unit, minimum_grade_names=entry.minimum_grade_names,
            ),
            exit_key="炼器-预览",
        )
    elif entry.result is not None:
        await send_player_markdown(reply.completed_values(entry.result), exit_key="炼器-成器")
    else:
        raise RuntimeError("炼器入口缺少回执结果")


@GameCommand.command(
    cmd="炼器",
    metadata={
        "scope": "专属",
        "guard_rule": "自主空闲或休息且可行动",
        "help": {
            "category": "炼制",
            "usage": ("炼器", "炼器 青苔石乳", "炼器 青苔石乳 2"),
            "order": 61,

            "text": "写完整器律且唯一, 材料足时消耗材料并开炉;缺材料或多解只回预览"},
    },
)
async def forging_root(game_user_id: str, message: str, message_context: MessageContext) -> None:
    feature = current_game_services().features.lianqi
    try:
        entry = await feature.enter_direct(game_user_id, message_context.request_id, message)
    except (ValueError, ForgingFeatureError) as exc:
        await send_craft_error(exc, command="炼器")
        return
    await _send_entry(entry)


@GameCommand.command(
    cmd="炼器目录",
    metadata={
        "scope": "专属",
        "guard_rule": "空闲或活动中",
        "help": {
            "category": "炼制",
            "usage": ("炼器目录", "炼器目录 法器", "炼器目录 青苔石乳"),
            "order": 62,

            "text": "目录列表只读;单条详情才查这一条的材料,不直接消耗"},
    },
)
async def forging_catalog(game_user_id: str, message: str) -> None:
    feature = current_game_services().features.lianqi
    try:
        entry = await feature.enter_catalog(game_user_id, message)
    except (ValueError, ForgingFeatureError) as exc:
        await send_craft_error(exc, command="炼器目录")
        return
    await _send_entry(entry, catalog=True)


__all__ = []
