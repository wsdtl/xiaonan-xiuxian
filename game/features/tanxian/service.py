"""普通探险的业务入口与展示编排。"""

from __future__ import annotations

from datetime import datetime

from game.core.action_group import ActionGroupError, ActionGroupService
from game.core.asset import AssetService
from game.core.data import JsonDataService
from game.core.exploration import (
    ExplorationError,
    ExplorationProgress,
    ExplorationService,
    ExplorationSettlement,
    ExplorationStartCommand,
    ExplorationStarted,
)
from game.core.item_catalog import ItemCatalogService
from game.core.medicine import MedicineError, MedicineService
from game.core.auto_travel import AutoTravelError, AutoTravelService

from .contracts import (
    ExplorationAction,
    ExplorationCopy,
    ExplorationEntry,
    ExplorationFeatureError,
)
from .presentation import actions, load_presentation


class ExplorationFeature:
    def __init__(
        self,
        data: JsonDataService,
        exploration: ExplorationService,
        items: ItemCatalogService,
        asset: AssetService,
        action_group: ActionGroupService,
        auto_travel: AutoTravelService,
        medicine: MedicineService | None = None,
    ) -> None:
        self._data = data
        self._enemy_numbers: dict[str, str] = {}
        self._exploration = exploration
        self._items = items
        self._asset = asset
        self._medicine = medicine
        self._action_group = action_group
        self._auto_travel = auto_travel
        self._copy: ExplorationCopy | None = None
        self._buttons = ()

    def initialize(self) -> None:
        if self._copy is not None:
            raise RuntimeError("探险玩法已经初始化")
        if not self._exploration.status().initialized:
            raise RuntimeError("探险核心必须先于玩法微服务启动")
        if not self._action_group.status().initialized:
            raise RuntimeError("行动编排核心必须先于探险玩法启动")
        self._action_group.require_common_action("探险", "探险玩法")
        self._copy, self._buttons = load_presentation(self._data)

    def copy(self) -> ExplorationCopy:
        if self._copy is None:
            raise RuntimeError("探险玩法尚未初始化")
        return self._copy

    async def start(self, game_user_id: str, request_id: str) -> ExplorationStarted:
        moved_to = ""
        try:
            replay = await self._exploration.committed_start(game_user_id, request_id)
            if replay is not None:
                return replay
            moved_to = await self._auto_travel.ensure_at_function(
                game_user_id, "探险", request_id, "空闲或托管且可行动"
            )
            participants = await self._action_group.participants(game_user_id)
            return await self._exploration.start(
                ExplorationStartCommand(game_user_id, request_id, participants)
            )
        except ActionGroupError as exc:
            message = (
                "当前正在跟随领队，只有领队可以发起探险（可发「探险」看进度，等领队统一结算）"
                if exc.code == "member_cannot_start"
                else "同行状态刚刚发生变化"
            )
            raise ExplorationFeatureError(message) from exc
        except AutoTravelError as exc:
            raise ExplorationFeatureError(str(exc)) from exc
        except ExplorationError as exc:
            message = f"已到达{moved_to }，但开始失败：{exc }" if moved_to else str(exc)
            raise ExplorationFeatureError(message) from exc

    async def enter_bare(self, game_user_id: str, request_id: str) -> ExplorationEntry:
        """探险：空闲开始，进行中看进度，已结束再开一轮。"""

        try:
            result = await self.progress(game_user_id)
        except ExplorationFeatureError:
            return ExplorationEntry(
                "started", started=await self.start(game_user_id, request_id)
            )
        if result.ended and not result.can_settle:
            return ExplorationEntry(
                "started", started=await self.start(game_user_id, request_id)
            )
        return ExplorationEntry("progress", progress=result)

    async def exit(self, game_user_id: str, request_id: str) -> ExplorationEntry:
        """结束探险：只结算当前进行中的探险；旧总结不重放。"""

        return ExplorationEntry(
            "settlement",
            settlement=await self.settle(game_user_id, request_id),
        )

    async def progress(
        self, game_user_id: str, *, now: datetime | None = None
    ) -> ExplorationProgress:
        try:
            return await self._exploration.progress(game_user_id, now=now)
        except ExplorationError as exc:
            raise ExplorationFeatureError(str(exc)) from exc

    async def settle(
        self, game_user_id: str, request_id: str, *, now: datetime | None = None
    ) -> ExplorationSettlement:
        try:
            return await self._exploration.settle(game_user_id, request_id, now=now)
        except ExplorationError as exc:
            raise ExplorationFeatureError(str(exc)) from exc

    def format_actions(self) -> tuple[object, ...]:
        """格式与提示类回执的动作：只给「查看帮助」——完整用法在帮助组件里。"""

        return actions(self._buttons, "格式", set())

    def start_actions(self) -> tuple[ExplorationAction, ...]:
        return actions(self._buttons, "开始", set())

    def progress_actions(
        self, ended: bool, can_settle: bool
    ) -> tuple[ExplorationAction, ...]:
        return actions(
            self._buttons,
            "进度",
            {"可以结算"} if ended and can_settle else set(),
        )

    def enemy_number(self, name: str) -> str:
        """按敌人名字取它的定义编号；取不到返回空串。

        敌人条目按编号取，名字要现从定义里的「名称」反查，所以起一次表就够。
        """
        wanted = str(name or "").strip()
        if not wanted:
            return ""
        if not self._enemy_numbers:
            self._enemy_numbers = {
                # 名字 → 编号；池成员键是编号，所以名字要取定义里的「名称」。
                str(value.get("名称") or key): str(value.get("编号") or "")
                for key, value in self._data.entity_fields("敌人", ["编号", "名称"])
            }
        return self._enemy_numbers.get(wanted, "")

    def weapon_name(self, weapon_id: str) -> str:
        """只按结算里的武器编号取展示名，不重算等级或归属。"""
        return str(self._data.entity("武器", weapon_id)["名称"])

    def item_label(self, item_id: str, grade_id: str) -> str:
        """结算页的"消耗/所得"里既有丹药也有基础物品，所以要分开取名字。

        丹药走丹药核心（它才是丹药数据的归属），基础物品才走物品目录；
        物品目录只装兽宝/灵植/灵矿那 582 条，拿它查丹药必炸（2026-10-14 实测）。
        """

        grade = self._asset.grade(grade_id).name
        try:
            return f"{grade }{self ._medicine .medicine_name (item_id )}"
        except MedicineError:
            return f"{grade }{self ._items .get (item_id ).name }"


__all__ = ["ExplorationFeature"]
