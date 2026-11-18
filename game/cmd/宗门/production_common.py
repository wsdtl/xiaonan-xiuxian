"""宗门灵脉、灵田命令。"""

from game.app import current_game_services
from game.features.zongmen_shengchan import SectProductionFeatureError

from . import production_reply
from ..reply_composer import send_game_reply
from typing import Any


async def dispatch(
    kind: str, game_user_id: str, query: str, request_id: str, manager: Any
) -> None:
    feature = current_game_services().features.zongmen_shengchan
    try:
        entry = await feature.enter(kind, game_user_id, request_id, query)
    except SectProductionFeatureError as exc:
        await send_game_reply(production_reply.error(feature.copy(), str(exc)))
        return
    if entry.kind == "view" and entry.view is not None:
        await send_game_reply(
            production_reply.viewed(
                feature.copy(), entry.view, feature.actions(entry.view)
            )
        )
    elif entry.kind == "started" and entry.result is not None:
        await send_game_reply(
            production_reply.started(
                feature.copy(),
                entry.result,
                feature.actions(entry.result.view),
            )
        )
    elif entry.kind == "collected" and entry.result is not None:
        await send_game_reply(
            production_reply.collected(
                feature.copy(),
                entry.result,
                feature.actions(entry.result.view),
            )
        )
    elif entry.kind == "terrains" and entry.view is not None:
        await send_game_reply(
            production_reply.terrains(
                feature.copy(), entry.view, feature.actions(entry.view)
            )
        )
    elif entry.kind == "placed" and entry.result is not None:
        await send_game_reply(
            production_reply.placed(
                feature.copy(), entry.result, feature.actions(entry.result.view)
            )
        )


__all__ = ["dispatch"]
