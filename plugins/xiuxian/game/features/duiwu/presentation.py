"""读取并投影按队伍状态可用的交互动作。"""

from __future__ import annotations

from collections.abc import Mapping

from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService
from plugins.xiuxian.game.features.button_definitions import project_buttons

from .contracts import TeamAction

_PAGES = frozenset({"未组队", "待处理邀请", "队长", "队员"})


def load_buttons(
    data: JsonDataService,
) -> tuple[Mapping[str, str], ...]:
    buttons = project_buttons(
        data.dataset("队伍按钮").get("按钮"),
        label="队伍按钮",
        keys=("页面", "编号", "命令", "行为", "样式"),
    )
    identities = tuple(button["编号"] for button in buttons)
    if len(identities) != len(set(identities)):
        raise JsonDataError("队伍按钮编号不能重复")
    if any(button["页面"] not in _PAGES for button in buttons):
        raise JsonDataError("队伍按钮使用了未知页面")
    return buttons


def actions(
    buttons: tuple[Mapping[str, str], ...], page: str
) -> tuple[TeamAction, ...]:
    return tuple(
        TeamAction(
            button["编号"],
            button["命令"],
            button["行为"],
            button["样式"],
        )
        for button in buttons
        if button["页面"] == page
    )


__all__ = ["actions", "load_buttons"]
