"""道侣完整页的共享渲染：查看与道侣存档共用。"""

from __future__ import annotations

from game.app import current_game_services
from game.features.daolv_jiejiao import CompanionAccessError
from game.features.daolv_peiyang import CompanionCultivationFeatureError
from message import DocumentMessage

from .character_overview import companion as companion_panel
from .reply_composer import send_game_reply


async def _companion_page(
    game_user_id: str, companion_id: str
) -> tuple[object, DocumentMessage] | None:
    services = current_game_services()
    weizhi = services.features.weizhi
    view = await weizhi.inspect_companion(game_user_id, companion_id)
    if view is None:
        return None
    try:
        cultivation = await services.features.daolv_peiyang.inspect(game_user_id)
    except CompanionCultivationFeatureError:
        cultivation = None
    try:
        interaction = await services.features.daolv_jiejiao.inspect(
            game_user_id, view.companion_id
        )
    except CompanionAccessError:
        interaction = None
    actions = (
        services.features.daolv_jiejiao.actions("查看", interaction)
        if interaction is not None
        else weizhi.nearby_cultivator_actions(1, False)
    )
    return view, companion_panel(
        view, weizhi.copy().cultivator_icon, actions, cultivation
    )


async def companion_document(
    game_user_id: str, companion_id: str
) -> DocumentMessage | None:
    page = await _companion_page(game_user_id, companion_id)
    return page[1] if page is not None else None


async def send_companion_page(
    game_user_id: str, companion_id: str, *, title: str = ""
) -> bool:
    page = await _companion_page(game_user_id, companion_id)
    if page is None:
        return False
    view, document = page
    await send_game_reply(document, title=title or f"查看 {view .name }")
    return True


__all__ = ["companion_document", "send_companion_page"]
