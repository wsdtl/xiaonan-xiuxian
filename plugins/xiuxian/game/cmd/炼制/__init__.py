"""个人炼制命令共用的正式品级与失败回执。"""

from __future__ import annotations

from launch import logger
from launch.adapter import current_message_context
from message.md_templates import markdown_literal
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.core.asset import ItemRefError
from plugins.xiuxian.game.features.liandan import AlchemyFeatureError
from plugins.xiuxian.game.features.lianqi import ForgingFeatureError
from plugins.xiuxian.game.features.lianzhen import FormationCraftFeatureError

from ..message_dispatch import send_player_markdown


def grade_name(value: object) -> str:
    """品级阈值在数据里只存两位编号，页面用它换正式名称；没写就回空串。"""

    text = str(value or "").strip()
    if not text:
        return ""
    return current_game_services().core.asset.grade(text).name


def spirit_stone_unit() -> str:
    """灵石消耗的计价单位：品级表里灵石面值最小的一档，改数据自动跟。"""

    return current_game_services().core.asset.spirit_stone_unit_grade_name()


_CraftError = AlchemyFeatureError | ForgingFeatureError | FormationCraftFeatureError

async def send_craft_error(kind: str, error: ValueError | _CraftError, *, command: str) -> None:
    from .failures import CraftUnknown, failure_for

    if isinstance(error, ItemRefError):
        reason = "物品格式"
    else:
        reason = error.reason if isinstance(error, _CraftError) else ""
    failure = failure_for(
        kind, reason,
        name=error.name if isinstance(error, _CraftError) else "",
        limit=error.limit if isinstance(error, (AlchemyFeatureError, FormationCraftFeatureError)) else 0,
        grades=error.grades if isinstance(error, FormationCraftFeatureError) else (),
        minimum=error.minimum if isinstance(error, FormationCraftFeatureError) else (),
    )
    if isinstance(failure, CraftUnknown):
        context = current_message_context()
        logger.exception(
            "个人炼制失败: 命令 {} 用户 {} 请求 {}", command,
            getattr(context, "game_user_id", ""), getattr(context, "request_id", ""),
        )
    await send_player_markdown(
        {"原因": failure.text()},
        exit_key="炼制-失败",
    )


__all__ = ["grade_name", "send_craft_error", "spirit_stone_unit"]
