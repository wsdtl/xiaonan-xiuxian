"""在聊天中提供平台聊天台入口。"""

from __future__ import annotations


from launch.paths import public_url
from message import SendAction

from ...command import GameCommand
from ...actions import navigation_button_label
from ...message_dispatch import send_player_markdown

router = None


@GameCommand.fullmatch(
    cmd="天道后台",
    metadata={"scope": "后台", "guard_rule": "始终可用", "hidden": True},
)
async def heavenly_dao_console() -> None:
    url = public_url("admin/console")
    await send_player_markdown(
        {"后台链接": url.replace(" ", "%20").replace(")", "%29")},
        exit_key="天道后台-页面",
        actions=(SendAction("heavenly_dao_console.open", navigation_button_label("后台"), url, behavior="link"),),
        use_exit_fallback=True,
    )


__all__ = ["router"]
