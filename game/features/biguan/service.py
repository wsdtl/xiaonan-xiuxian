"""闭关参与者解析、结算与展示编排。"""

from __future__ import annotations

from datetime import datetime

from game.core.action_group import ActionGroupError, ActionGroupService
from game.core.asset import AssetService
from game.core.data import JsonDataService
from game.core.retreat import (
    RetreatError,
    RetreatProgress,
    RetreatService,
    RetreatSettlement,
    RetreatStartCommand,
    RetreatStarted,
)
from game.core.auto_travel import AutoTravelError, AutoTravelService

from .contracts import (
    RetreatAction,
    RetreatCopy,
    RetreatEntry,
    RetreatFeatureError,
)
from .presentation import actions, load_presentation


class RetreatFeature:
    def __init__(
        self,
        data: JsonDataService,
        retreat: RetreatService,
        asset: AssetService,
        action_group: ActionGroupService,
        auto_travel: AutoTravelService,
    ) -> None:
        self._data = data
        self._retreat = retreat
        self._asset = asset
        self._action_group = action_group
        self._auto_travel = auto_travel
        self._copy: RetreatCopy | None = None
        self._buttons = ()

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("闭关玩法已经初始化")
        if not self._retreat.status().initialized:
            raise RuntimeError("闭关核心必须先于闭关玩法启动")
        if not self._action_group.status().initialized:
            raise RuntimeError("行动编排核心必须先于闭关玩法启动")
        self._action_group.require_common_action("闭关", "闭关玩法")
        self._copy, self._buttons = load_presentation(self._data)

    def copy(self) -> RetreatCopy:
        if self._copy is None:
            raise RuntimeError("闭关玩法尚未初始化")
        return self._copy

    async def start(self, game_user_id: str, request_id: str) -> RetreatStarted:
        moved_to = ""
        try:
            replay = await self._retreat.committed_start(game_user_id, request_id)
            if replay is not None:
                return replay
            moved_to = await self._auto_travel.ensure_at_function(
                game_user_id, "闭关", request_id, "空闲或托管"
            )
            participants = await self._action_group.participants(game_user_id)
            return await self._retreat.start(
                RetreatStartCommand(game_user_id, request_id, participants)
            )
        except ActionGroupError as exc:
            message = (
                "当前正在跟随领队，只有领队可以发起闭关（可发「闭关」看进度，等领队统一出关）"
                if exc.code == "member_cannot_start"
                else "同行状态刚刚发生变化"
            )
            raise RetreatFeatureError(message) from exc
        except AutoTravelError as exc:
            raise RetreatFeatureError(str(exc)) from exc
        except RetreatError as exc:
            message = f"已到达{moved_to }，但开始失败：{exc }" if moved_to else str(exc)
            raise RetreatFeatureError(message) from exc

    async def enter_bare(self, game_user_id: str, request_id: str) -> RetreatEntry:
        """闭关：空闲开始，进行中看进度，已出关再开一轮。"""

        try:
            result = await self.progress(game_user_id)
        except RetreatFeatureError:
            return RetreatEntry(
                "started", started=await self.start(game_user_id, request_id)
            )
        if result.settled and not result.can_end:
            return RetreatEntry(
                "started", started=await self.start(game_user_id, request_id)
            )
        return RetreatEntry("progress", progress=result)

    async def exit(self, game_user_id: str, request_id: str) -> RetreatEntry:
        """出关：只结算当前进行中的闭关；旧总结不重放。"""

        return RetreatEntry(
            "settlement",
            settlement=await self.settle(game_user_id, request_id),
        )

    async def progress(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> RetreatProgress:
        try:
            return await self._retreat.progress(game_user_id, now=now)
        except RetreatError as exc:
            raise RetreatFeatureError(str(exc)) from exc

    async def settle(
        self, game_user_id: str, request_id: str, *, now: datetime | None = None
    ) -> RetreatSettlement:
        try:
            return await self._retreat.settle(game_user_id, request_id, now=now)
        except RetreatError as exc:
            raise RetreatFeatureError(str(exc)) from exc

    def format_actions(self) -> tuple[RetreatAction, ...]:
        """格式与提示类回执的动作：只给「查看帮助」——完整用法在帮助组件里。"""

        return actions(self._buttons, "格式", set())

    def started_actions(self) -> tuple[RetreatAction, ...]:
        return actions(self._buttons, "开始", {"可以出关"})

    def progress_actions(self, can_end: bool) -> tuple[RetreatAction, ...]:
        return actions(self._buttons, "进度", {"可以出关"} if can_end else set())

    def cultivation_label(self, content_id: str, grade_id: str) -> str:
        name = str(self._data.entity("功法", content_id).get("名称") or content_id)
        return f"{self ._asset .grade (grade_id ).name }{name }"


__all__ = ["RetreatFeature"]
