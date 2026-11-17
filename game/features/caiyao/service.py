"""采药参与者解析与展示编排。"""

from __future__ import annotations

from datetime import datetime

from game.core.action_group import ActionGroupError, ActionGroupService
from game.core.asset import AssetService
from game.core.data import JsonDataService
from game.core.gathering import (
    GatheringError,
    GatheringProgress,
    GatheringService,
    GatheringSettlement,
    GatheringStartCommand,
    GatheringStarted,
)

from .contracts import (
    HerbGatheringAction,
    HerbGatheringCopy,
    HerbGatheringEntry,
    HerbGatheringFeatureError,
)
from .presentation import actions, load_presentation

KIND = "采药"


class HerbGatheringFeature:
    def __init__(
        self,
        data: JsonDataService,
        gathering: GatheringService,
        asset: AssetService,
        action_group: ActionGroupService,
    ) -> None:
        self._data = data
        self._gathering = gathering
        self._asset = asset
        self._action_group = action_group
        self._copy: HerbGatheringCopy | None = None
        self._buttons: tuple[dict[str, str], ...] | tuple = ()

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("采药玩法已经初始化")
        self._gathering.mode_status(KIND)
        if not self._action_group.status().initialized:
            raise RuntimeError("行动编排核心必须先于采药玩法启动")
        self._action_group.require_common_action("采药", "采药玩法")
        self._copy, self._buttons = load_presentation(self._data)

    def copy(self) -> HerbGatheringCopy:
        if self._copy is None:
            raise RuntimeError("采药玩法尚未初始化")
        return self._copy

    async def start(self, game_user_id: str, request_id: str) -> GatheringStarted:
        try:
            replay = await self._gathering.committed_start(KIND, game_user_id, request_id)
            if replay is not None:
                return replay
            participants = await self._action_group.participants(game_user_id)
            return await self._gathering.start(
                GatheringStartCommand(KIND, game_user_id, request_id, participants)
            )
        except ActionGroupError as exc:
            message = (
                "当前正在跟随领队，只有领队可以发起采药（可看采药，等领队统一结束）"
                if exc.code == "member_cannot_start"
                else "同行状态刚刚发生变化"
            )
            raise HerbGatheringFeatureError(message) from exc
        except (GatheringError, ValueError) as exc:
            raise HerbGatheringFeatureError(str(exc)) from exc

    async def enter_bare(
        self, game_user_id: str, request_id: str
    ) -> HerbGatheringEntry:
        """采药：空闲开始，进行中看进度，已结束再开一轮。"""

        try:
            result = await self.progress(game_user_id)
        except HerbGatheringFeatureError:
            return HerbGatheringEntry(
                "started", started=await self.start(game_user_id, request_id)
            )
        if result.settled and not result.can_end:
            return HerbGatheringEntry(
                "started", started=await self.start(game_user_id, request_id)
            )
        return HerbGatheringEntry("progress", progress=result)

    async def exit(self, game_user_id: str, request_id: str) -> HerbGatheringEntry:
        """结束采药：只结算当前进行中的会话。"""

        return HerbGatheringEntry(
            "settlement", settlement=await self.settle(game_user_id, request_id)
        )

    async def progress(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> GatheringProgress:
        try:
            return await self._gathering.progress(KIND, game_user_id, now=now)
        except (GatheringError, ValueError) as exc:
            raise HerbGatheringFeatureError(str(exc)) from exc

    async def settle(
        self, game_user_id: str, request_id: str, *, now: datetime | None = None
    ) -> GatheringSettlement:
        try:
            return await self._gathering.settle(KIND, game_user_id, request_id, now=now)
        except (GatheringError, ValueError) as exc:
            raise HerbGatheringFeatureError(str(exc)) from exc

    def format_actions(self) -> tuple[object, ...]:
        """格式与提示类回执的动作：只给「查看帮助」——完整用法在帮助组件里。"""

        return actions(self._buttons, "格式", set())

    def started_actions(self) -> tuple[HerbGatheringAction, ...]:
        return actions(self._buttons, "开始", {"可以结束"})

    def progress_actions(self, can_end: bool) -> tuple[HerbGatheringAction, ...]:
        return actions(self._buttons, "进度", {"可以结束"} if can_end else set())

    def item_name(self, item_id: str) -> str:
        """只取名字（不带品级），给「查看」这类联动当参数用。"""
        item = self._data.entity("基础物品", item_id)
        return str(item.get("名称") or item_id)

    def item_label(self, item_id: str, grade_id: str) -> str:
        item = self._data.entity("基础物品", item_id)
        return f"{self ._asset .grade (grade_id ).name }{item .get ('名称')or item_id }"


__all__ = ["HerbGatheringFeature"]
