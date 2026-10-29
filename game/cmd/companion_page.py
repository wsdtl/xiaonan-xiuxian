"""道侣完整页的共享渲染：查看与道侣存档共用。"""
from __future__ import annotations

from game.app import current_game_services
from game.features.daolv_jiejiao import CompanionAccessError
from game.features.daolv_peiyang import CompanionCultivationFeatureError
from message import DocumentMessage

from .character_overview import companion as companion_panel
from .reply_composer import send_game_reply


async def companion_document(user_id: str, companion_id: str) -> DocumentMessage | None:
    services = current_game_services()
    weizhi = services.features.weizhi
    view = await weizhi.inspect_companion(user_id, companion_id)
    if view is None:
        return None
    try:
        cultivation = await services.features.daolv_peiyang.inspect(user_id)
    except CompanionCultivationFeatureError:
        cultivation = None
    try:
        interaction = await services.features.daolv_jiejiao.inspect(
            user_id, view.companion_id
        )
    except CompanionAccessError:
        interaction = None
    actions = (
        services.features.daolv_jiejiao.actions("查看", interaction)
        if interaction is not None
        else weizhi.nearby_cultivator_actions(1, False)
    )
    return companion_panel(view, weizhi.copy().cultivator_icon, actions, cultivation)


async def send_companion_page(
    user_id: str, companion_id: str, *, title: str = ""
) -> bool:
    document = await companion_document(user_id, companion_id)
    if document is None:
        return False
    await send_game_reply(document, title=title or None)
    return True


__all__ = ["companion_document", "send_companion_page"]
