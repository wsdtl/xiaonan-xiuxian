"""读取宗门展示 JSON。"""

from __future__ import annotations

from collections.abc import Mapping

from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService
from plugins.xiuxian.game.features.presentation import (
    project_buttons,
)

from .contracts import SectAction

_PAGES = frozenset({"未加入", "待处理邀请", "宗主", "长老", "弟子"})


def load_presentation(
    data: JsonDataService,
) -> tuple[Mapping[str, str], ...]:
    buttons = project_buttons(
        data.dataset("宗门页面按钮").get("园区-按钮"),
        label="宗门按钮",
        keys=("页面", "编号", "命令", "行为", "样式"),
    )
    if len({button["编号"] for button in buttons}) != len(buttons):
        raise JsonDataError("宗门按钮编号不能重复")
    if any(button["页面"] not in _PAGES for button in buttons):
        raise JsonDataError("宗门按钮使用了未知页面")
    return buttons


def actions(
    buttons: tuple[Mapping[str, str], ...], page: str
) -> tuple[SectAction, ...]:
    return tuple(
        SectAction(
            button["编号"],
            button["命令"],
            button["行为"],
            button["样式"],
        )
        for button in buttons
        if button["页面"] == page
    )


__all__ = ["actions", "load_presentation"]
