"""宗门灵脉、灵田命令。"""

from launch import logger
from plugins.xiuxian.game.app import current_game_services
from plugins.xiuxian.game.features.zongmen_shengchan import (
    ProductionFailure, ProductionUnknown, SectProductionFeatureError,
)

from . import production_md_reply
from ..message_dispatch import send_player_markdown
from typing import Literal


async def dispatch(
    command: Literal["灵田", "灵脉"], game_user_id: str, query: str, request_id: str
) -> None:
    """`command` 是调用方传入的命令词（灵田/灵脉）：既选设施，也决定出口键。"""

    feature = current_game_services().features.zongmen_shengchan
    try:
        entry = await feature.enter(command, game_user_id, request_id, query)
    except (ProductionFailure, SectProductionFeatureError) as exc:
        failure = exc if isinstance(exc, ProductionFailure) else ProductionUnknown(command)
        if isinstance(failure, ProductionUnknown):
            logger.exception("宗门生产失败: 设施 {} 用户 {} 请求 {}", command, game_user_id, request_id)
        await send_player_markdown(
            {"原因": failure.text()},
            exit_key="灵田-失败" if command == "灵田" else "灵脉-失败",
        )
        return
    if entry.kind == "view" and entry.view is not None:
        view = entry.view
        await send_player_markdown(
            production_md_reply.viewed_values(view),
            exit_key="灵田-页面" if command == "灵田" else "灵脉-页面",
        )
    elif entry.kind == "terrains" and entry.view is not None:
        await send_player_markdown(
            production_md_reply.terrain_values(entry.view),
            exit_key="灵田-选地形" if command == "灵田" else "灵脉-选地形",
        )
    elif entry.kind == "started" and entry.result is not None:
        await send_player_markdown(
            production_md_reply.viewed_values(entry.result.view),
            exit_key="灵田-开启" if command == "灵田" else "灵脉-开启",
        )
    elif entry.kind == "collected" and entry.result is not None:
        await send_player_markdown(
            production_md_reply.settlement_values(entry.result),
            exit_key="灵田-收取" if command == "灵田" else "灵脉-收取",
        )
    elif entry.kind == "placed" and entry.result is not None:
        await send_player_markdown(
            production_md_reply.settlement_values(entry.result),
            exit_key="灵田-地形" if command == "灵田" else "灵脉-地形",
        )


__all__ = ["dispatch"]
