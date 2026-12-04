"""普通探险的业务入口与展示编排。"""

from __future__ import annotations

from datetime import datetime

from plugins.xiuxian.game.core.action_group import ActionGroupError, ActionGroupService
from plugins.xiuxian.game.core.asset import AssetService
from plugins.xiuxian.game.core.data import JsonDataService, resource_definitions
from plugins.xiuxian.game.core.database import DatabaseError
from plugins.xiuxian.game.core.exploration import (
    ExplorationConflictError,
    ExplorationError,
    ExplorationLeaderRequiredError,
    ExplorationNoActiveError,
    ExplorationProgress,
    ExplorationService,
    ExplorationSettlement,
    ExplorationStartCommand,
    ExplorationStarted,
)
from plugins.xiuxian.game.core.auto_travel import AutoTravelError, AutoTravelService
from plugins.xiuxian.game.core.location import LocationError
from plugins.xiuxian.game.core.player_state import PlayerStateError
from plugins.xiuxian.game.features.character_panel import ResourcePanel, load_resource_panel
from ...core.service_base import InitializedService

from .contracts import (
    ExplorationEntry,
    ExplorationFeatureError,
)
from .failures import (
    ActivityConflict, AlreadyArrived, ExplorationUnknown, FellowsBusy, FellowsChanged, LeaderSettles, LeaderStarts, NoActiveExploration, TravelUnavailable,
)


class ExplorationFeature(InitializedService):
    def __init__(
        self,
        data: JsonDataService,
        exploration: ExplorationService,
        asset: AssetService,
        action_group: ActionGroupService,
        auto_travel: AutoTravelService,
    ) -> None:
        super().__init__(
            "探险玩法尚未初始化",
            "探险玩法已经初始化",
        )
        self._data = data
        self._enemy_numbers: dict[str, str] = {}
        self._exploration = exploration
        self._asset = asset
        self._action_group = action_group
        self._auto_travel = auto_travel

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._exploration.status().initialized:
            raise RuntimeError("探险核心必须先于玩法微服务启动")
        if not self._action_group.status().initialized:
            raise RuntimeError("行动编排核心必须先于探险玩法启动")
        self._action_group.require_common_action("探险", "探险玩法")
        self._initialized = True

    def resources(self) -> ResourcePanel:
        """结算页资源表：集合、展示顺序与上限属性都来自 战斗/定义/资源.json。"""

        return load_resource_panel(resource_definitions(self._data))

    async def start(
        self, game_user_id: str, request_id: str, *, single_battle: bool = False,
        tier: str | None = None,
    ) -> ExplorationStarted:
        moved_to = ""
        try:
            replay = await self._exploration.committed_start(game_user_id, request_id)
            if replay is not None:
                return replay
            moved_to = await self._auto_travel.ensure_at_function(
                game_user_id, "探险", request_id, "空闲或托管且可行动"
            )
            group = await self._action_group.resolve(game_user_id)
            guards = await self._action_group.plan_guard(group, "空闲或托管且可行动")
            participants = group.participant_user_ids
            return await self._exploration.start(
                ExplorationStartCommand(
                    owner_user_id=game_user_id,
                    request_id=request_id,
                    participant_user_ids=participants,
                    single_battle=single_battle,
                    tier=tier,
                ),
                guard_operations=guards,
            )
        except ActionGroupError as exc:
            raise _exploration_failure(exc.code, moved_to) from exc
        except AutoTravelError as exc:
            raise TravelUnavailable() from exc
        except (ExplorationError, DatabaseError, LocationError, PlayerStateError) as exc:
            raise _feature_error(exc, location=moved_to) from exc

    async def enter_bare(
        self, game_user_id: str, request_id: str, *, single_battle: bool = False,
        tier: str | None = None,
    ) -> ExplorationEntry:
        """探险：空闲开始，进行中看进度，已结束再开一轮。"""

        try:
            result = await self.progress(game_user_id)
        except ExplorationFeatureError as exc:
            if not isinstance(exc, NoActiveExploration):
                raise
        else:
            if not result.ended or result.can_settle:
                return ExplorationEntry("progress", progress=result)
        return ExplorationEntry(
            "started", started=await self.start(
                game_user_id, request_id, single_battle=single_battle, tier=tier,
            )
        )

    async def progress_or_replay(self, game_user_id: str, request_id: str) -> ExplorationEntry:
        """只读当前进度，活动已结束时允许回放原开始回执。"""
        try:
            progress = await self.progress(game_user_id)
        except ExplorationFeatureError as exc:
            if not isinstance(exc, NoActiveExploration):
                raise
            try:
                replay = await self._exploration.committed_start(game_user_id, request_id)
            except (ExplorationError, DatabaseError) as replay_error:
                raise _feature_error(replay_error) from replay_error
            if replay is None:
                raise
            return ExplorationEntry("started", started=replay)
        return ExplorationEntry("progress", progress=progress)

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
        except (ExplorationError, DatabaseError, PlayerStateError) as exc:
            raise _feature_error(exc) from exc

    async def settle(
        self,
        game_user_id: str,
        request_id: str,
        *,
        now: datetime | None = None,
        expected_session_id: str | None = None,
        battle_count: int | None = None,
    ) -> ExplorationSettlement:
        try:
            return await self._exploration.settle(
                game_user_id,
                request_id,
                now=now,
                expected_session_id=expected_session_id,
                battle_count=battle_count,
            )
        except (ExplorationError, DatabaseError, PlayerStateError) as exc:
            raise _feature_error(exc) from exc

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

    def item_names(self, item_id: str, grade_id: str) -> tuple[str, str]:
        for category in self._data.build_card_sections():
            card = self._data.entities(category).get(item_id)
            if card is not None:
                return str(card["名称"]), self._asset.grade(grade_id).name
        return self._asset.inventory_names(item_id, grade_id)


def _feature_error(exc: Exception, *, location: str = "") -> ExplorationFeatureError:
    if isinstance(exc, ExplorationNoActiveError):
        code = "no_active"
    elif isinstance(exc, ExplorationLeaderRequiredError):
        code = "leader_required"
    elif isinstance(exc, ExplorationConflictError):
        code = "conflict"
    else:
        code = "unavailable"
    return _exploration_failure(code, location)


__all__ = ["ExplorationFeature"]


def _exploration_failure(code: str, location: str = ""):
    if code == "already_arrived":
        return AlreadyArrived(location)
    if code in {"no_active", "no_active_exploration"}:
        return NoActiveExploration()
    if code == "leader_settles":
        return LeaderSettles()
    if code == "leader_starts":
        return LeaderStarts()
    if code == "member_busy":
        return FellowsBusy()
    if code in {"fellowship_conflict", "group_changed"}:
        return FellowsChanged()
    if code == "travel_unavailable":
        return TravelUnavailable()
    if code == "conflict":
        return ActivityConflict()
    return ExplorationUnknown()
