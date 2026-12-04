"""查看角色流程编排。"""

from __future__ import annotations

from launch import logger
from plugins.xiuxian.game.core.bloodline import BloodlineService
from plugins.xiuxian.game.core.character import (
    CharacterNotFoundError,
    CharacterPublicProfile,
    CharacterService,
    CharacterStateError,
)
from plugins.xiuxian.game.core.companion import CompanionCultivationError, CompanionError, CompanionService
from plugins.xiuxian.game.core.hosting import HostingError, HostingService
from plugins.xiuxian.game.core.injury import PLAYER_KEY, InjuryService, InjuryStack
from plugins.xiuxian.game.core.innate_treasure import InnateTreasureService
from plugins.xiuxian.game.core.location import LocationService
from plugins.xiuxian.game.core.player_state import PlayerStateService
from plugins.xiuxian.game.core.sect import SectService
from plugins.xiuxian.game.core.world import LocationQuery, WorldService
from ...core.service_base import InitializedService

from .contracts import (
    CharacterOverviewError,
    CharacterOverviewMissingError,
    CharacterOverviewResult,
)


class CharacterOverviewFeature(InitializedService):
    """组合角色资产、位置与当前玩家状态。"""

    def __init__(
        self,
        character: CharacterService,
        player_state: PlayerStateService,
        world: WorldService,
        location: LocationService,
        injury: InjuryService,
        innate_treasure: InnateTreasureService,
        hosting: HostingService,
        bloodline: BloodlineService,
        companion: CompanionService,
        sect: SectService,
    ) -> None:
        super().__init__(
            "查看角色玩法微服务尚未初始化",
            "查看角色玩法微服务已经初始化",
        )
        self._character = character
        self._player_state = player_state
        self._world = world
        self._location = location
        self._injury = injury
        self._innate_treasure = innate_treasure
        self._hosting = hosting
        self._bloodline = bloodline
        self._companion = companion
        self._sect = sect

    def initialize(self) -> None:
        self._require_uninitialized()
        if not self._character.status().initialized:
            raise RuntimeError("角色核心微服务必须先于查看角色玩法启动")
        if not self._player_state.status().initialized:
            raise RuntimeError("玩家状态微服务必须先于查看角色玩法启动")
        if not self._world.status().initialized:
            raise RuntimeError("世界地点微服务必须先于查看角色玩法启动")
        if not self._location.status().initialized:
            raise RuntimeError("玩家位置微服务必须先于查看角色玩法启动")
        if not self._injury.status().initialized:
            raise RuntimeError("长期伤势核心必须先于查看角色玩法启动")
        if not self._innate_treasure.status().initialized:
            raise RuntimeError("先天灵宝核心必须先于查看角色玩法启动")
        if not self._hosting.status().initialized:
            raise RuntimeError("托管核心必须先于查看角色玩法启动")
        if not self._bloodline.status().initialized:
            raise RuntimeError("血脉核心必须先于查看角色玩法启动")
        if not self._companion.status().initialized:
            raise RuntimeError("道侣核心必须先于查看角色玩法启动")
        self._initialized = True

    async def public_profile(self, game_user_id: str) -> CharacterPublicProfile | None:
        """读取指定账号的公开人物资料。"""

        try:
            profiles = await self._character.public_profiles((game_user_id,))
        except CharacterStateError:
            return None
        return profiles[0] if profiles else None

    async def own_name(self, game_user_id: str) -> str:
        profile = await self.public_profile(game_user_id)
        return profile.name if profile else ""

    async def inspect(self, game_user_id: str) -> CharacterOverviewResult:
        if not self._initialized:
            raise RuntimeError("查看角色玩法微服务尚未初始化")
        try:
            character = await self._character.profile(game_user_id)
        except CharacterNotFoundError as exc:
            raise CharacterOverviewMissingError(str(exc)) from exc
        except CharacterStateError as exc:
            raise CharacterOverviewError(str(exc)) from exc
        state = await self._player_state.current(game_user_id)
        if state is None:
            raise CharacterOverviewError("人物缺少玩家状态")
        player_location = await self._location.current(game_user_id)
        location = self._world.locate(LocationQuery(xy=player_location.xy))
        equipped_counts = {
            category: sum(
                content.category == category for content in character.equipped_content
            )
            for category, _ in character.cultivation_slots
        }
        injury_state = await self._injury.state(game_user_id, PLAYER_KEY)
        treasure_status = self._innate_treasure.status()
        active_treasure = await self._innate_treasure.active(game_user_id)
        try:
            hosting = await self._hosting.current(game_user_id)
        except HostingError as exc:
            raise CharacterOverviewError(str(exc)) from exc
        companion_automatic_medicine = None
        try:
            companion = await self._companion.active_instance(game_user_id)
        except CompanionCultivationError:
            pass
        except CompanionError as exc:
            logger.opt(exception=exc).warning("人物面板读取同行道侣失败，账号={}", game_user_id)
        else:
            companion_automatic_medicine = companion.instance.automatic_medicine
        space_name = ""
        if player_location.space_type != "地表":
            space_name = await self._sect.member_space_name(game_user_id, player_location.space_id)
        return CharacterOverviewResult(
            character=character,
            bloodlines=self._bloodline.bloodlines(character.dna),
            companion_automatic_medicine=companion_automatic_medicine,
            xy=player_location.xy,
            location_name=location.location_name,
            region=location.region,
            terrain=location.terrain,
            altitude=location.altitude,
            states=tuple(
                (
                    state_type,
                    (
                        "托管暂停"
                        if state_type == "控制"
                        and slot.name == "托管中"
                        and hosting is not None
                        and hosting.status == "已暂停"
                        else slot.name
                    ),
                )
                for state_type, slot in state.states.items()
            ),
            cultivation_usage=tuple(
                (category, equipped_counts[category], total)
                for category, total in character.cultivation_slots
            ),
            injuries=tuple(
                InjuryStack(entry.injury_id, entry.name, entry.stacks)
                for entry in injury_state.entries
            ),
            innate_treasure=active_treasure,
            innate_treasure_usage=(
                1 if active_treasure is not None else 0,
                treasure_status.slot_count,
            ),
            altitude_unit=self._world.altitude_unit,
            space_type=player_location.space_type,
            space_name=space_name,
        )


__all__ = ["CharacterOverviewFeature"]
