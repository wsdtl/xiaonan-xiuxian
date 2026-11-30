"""宗门战玩法入口与展示数据解释。"""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
from dataclasses import dataclass
from typing import Any

from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService
from plugins.xiuxian.game.core.database import StateConflictError
from plugins.xiuxian.game.core.player_state import PlayerStateError
from plugins.xiuxian.game.core.sect_war import (
    SectWarError,
    SectWarHistoryPage,
    SectWarService,
    SectWarView,
)
from plugins.xiuxian.game.core.sect_war.failures import SectChanged
from plugins.xiuxian.game.features.presentation import project_buttons


@dataclass(frozen=True)
class SectWarAction:
    action_id: str
    command: str
    behavior: str
    style: str


class SectWarFeature:
    def __init__(self, data: JsonDataService, war: SectWarService) -> None:
        self._data = data
        self._war = war
        self._buttons: tuple[Mapping[str, str], ...] | None = None

    def initialize(self) -> None:
        if self._buttons is not None:
            raise RuntimeError("宗门战玩法已经初始化")
        if not self._war.status().initialized:
            raise RuntimeError("宗门战核心必须先于玩法微服务启动")
        buttons = project_buttons(
            self._data.dataset("宗门战页面按钮").get("按钮"),
            label="宗门战按钮",
            keys=("状态", "编号", "命令", "行为", "样式"),
        )
        if len({button["编号"] for button in buttons}) != len(buttons):
            raise JsonDataError("宗门战按钮编号不能重复")
        self._buttons = buttons

    async def challenge(
        self, game_user_id: str, target: str, request_id: str
    ) -> SectWarView:
        return await self._pass(self._war.challenge(game_user_id, target, request_id))

    async def accept(self, game_user_id: str, request_id: str) -> SectWarView:
        return await self._pass(self._war.accept_and_start(game_user_id, request_id))

    async def reject(self, game_user_id: str, request_id: str) -> SectWarView:
        return await self._pass(self._war.reject(game_user_id, request_id))

    async def withdraw(self, game_user_id: str, request_id: str) -> SectWarView:
        return await self._pass(self._war.withdraw(game_user_id, request_id))

    async def current(self, game_user_id: str, request_id: str = "") -> SectWarView:
        return await self._pass(self._war.current(game_user_id, request_id))

    async def view(self, game_user_id: str, war_id: str) -> SectWarView:
        return await self._pass(self._war.view(game_user_id, war_id))

    async def _pass(self, awaitable: Awaitable[Any]) -> Any:
        try:
            return await awaitable
        except (StateConflictError, PlayerStateError) as exc:
            raise SectChanged() from exc

    def actions(self, status: str) -> tuple[SectWarAction, ...]:
        if self._buttons is None:
            raise RuntimeError("宗门战玩法尚未初始化")
        return tuple(
            SectWarAction(
                button["编号"],
                button["命令"],
                button["行为"],
                button["样式"],
            )
            for button in self._buttons
            if button["状态"] == status
        )


__all__ = [
    "SectWarAction",
    "SectWarError",
    "SectWarFeature",
    "SectWarHistoryPage",
    "SectWarView",
]
