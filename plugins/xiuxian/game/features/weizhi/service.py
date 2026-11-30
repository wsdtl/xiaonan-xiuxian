"""当前位置、本地修士和附近对象的玩法编排。"""

from __future__ import annotations

from plugins.xiuxian.game.core.location import LocationMissingError, LocationService

import asyncio
import math
from collections.abc import Mapping, Sequence
from dataclasses import replace

from plugins.xiuxian.game.core.character import CharacterService
from plugins.xiuxian.game.core.companion import CompanionError
from plugins.xiuxian.game.core.character import CharacterPublicProfile

from .contracts import CompanionView
from plugins.xiuxian.game.core.companion import CompanionService, LocalCultivator
from plugins.xiuxian.game.core.data import JsonDataError, JsonDataService, positive_int
from plugins.xiuxian.game.core.player_state import PlayerStateService
from plugins.xiuxian.game.core.sect import SectService
from plugins.xiuxian.game.core.team import TeamService
from plugins.xiuxian.game.core.world import LocationQuery, LocationView, WorldService
from plugins.xiuxian.game.features.character_panel import CharacterPanel
from plugins.xiuxian.game.features.character_panel import character_panel as build_character_panel
from plugins.xiuxian.game.core.data import require_mapping

from .contracts import (
    StatusView,
    CurrentPositionView,
    NearbyCultivatorPage,
    NearbyCultivatorView,
    NearbyOverview,
    NearbyQueryResult,
    NearbyWorldLocation,
    NearbyWorldLocations,
    PositionAction,
)
from .presentation import ButtonTemplate, load_position_presentation, render_action


class PositionFeature:
    """组合位置、世界、人物公开摘要、状态和本地修士。"""

    def __init__(
        self,
        data: JsonDataService,
        world: WorldService,
        location: LocationService,
        character: CharacterService,
        player_state: PlayerStateService,
        companion: CompanionService,
        team: TeamService,
        sect: SectService,
    ) -> None:
        self._data = data
        self._world = world
        self._location = location
        self._character = character
        self._player_state = player_state
        self._companion = companion
        self._team = team
        self._sect = sect
        self._initialized = False
        self._location_limit = 0
        self._rounding_step = 0
        self._function_actions: dict[str, PositionAction] = {}
        self._directions: Mapping[tuple[int, int], str] = {}
        self._buttons: tuple[ButtonTemplate, ...] = ()

    def initialize(self) -> None:
        if self._initialized:
            raise RuntimeError("位置查看玩法微服务已经初始化")
        for initialized, label in (
            (self._world.status().initialized, "世界核心"),
            (self._location.status().initialized, "玩家位置核心"),
            (self._character.status().initialized, "角色核心"),
            (self._player_state.status().initialized, "人物状态核心"),
            (self._companion.status().initialized, "世界道侣核心"),
            (self._sect.status().initialized, "宗门核心"),
        ):
            if not initialized:
                raise RuntimeError(f"{label }必须先于位置查看玩法启动")
        nearby = self._data.dataset("位置页面规则").get("附近")
        nearby_rule = require_mapping(nearby, "附近.json")
        location_rule = require_mapping(nearby_rule.get("地点"), "附近.地点")
        self._location_limit = positive_int(
            location_rule.get("最多数量"), "附近.地点.最多数量"
        )
        presentation = load_position_presentation(self._data.dataset("位置页面配置"))
        self._validate_function_buttons(presentation.open_functions)
        self._rounding_step = presentation.rounding_step
        self._function_actions = {
            template.function: render_action(template, {})
            for template in presentation.buttons
            if template.function
        }
        self._directions = presentation.directions
        self._buttons = presentation.buttons
        self._initialized = True

    def character_panel(self) -> CharacterPanel:
        """人物/道侣面板的只读资源表与基础属性；顺序与上限属性来自 战斗/定义/资源.json。"""

        self._require_initialized()
        return build_character_panel(self._data)

    def position_actions(self, location: LocationView) -> tuple[PositionAction, ...]:
        """只按地点可用功能生成按钮；地形池和位置按钮都不参与。"""

        self._require_initialized()
        available = set(location.available_functions)
        return tuple(
            action for function, action in self._function_actions.items()
            if function in available
        )

    def nearby_overview_actions(
        self,
        locations: Sequence[NearbyWorldLocation] = (),
        *,
        surface: bool = True,
    ) -> tuple[PositionAction, ...]:
        self._require_initialized()
        return self._location_entry_actions(locations) + self._actions_for(
            "概览", surface=surface
        )

    def nearby_cultivator_actions(
        self, *, surface: bool = True
    ) -> tuple[PositionAction, ...]:
        self._require_initialized()
        return self._actions_for("修士", surface=surface)

    def nearby_location_actions(
        self, locations: Sequence[NearbyWorldLocation]
    ) -> tuple[PositionAction, ...]:
        self._require_initialized()
        result = list(self._location_entry_actions(locations))
        result.extend(self._actions_for("地点"))
        return tuple(result)

    async def status_summary(self, game_user_id: str) -> StatusView:
        """只看现在在干什么：位置、空间、状态标签与可用守卫。"""

        if not self._initialized:
            raise RuntimeError("位置查看玩法微服务尚未初始化")
        position = await self.current(game_user_id)
        snapshot = await self._player_state.current(game_user_id)
        names = tuple(
            slot.name for slot in (snapshot.states.values() if snapshot else ())
        )
        return StatusView(
            place_name=position.location.location_name,
            terrain=position.location.terrain,
            xy=position.location.xy,
            space_type=position.space_type,
            space_name=position.space_name,
            states=names,
            guards=(),
        )

    async def current(self, game_user_id: str) -> CurrentPositionView:
        self._require_initialized()
        current, active = await asyncio.gather(
            self._location.current(game_user_id),
            self._companion.active(game_user_id),
        )
        location = self._visible_location(
            self._world.locate(LocationQuery(xy=current.xy))
        )
        if current.space_type != "地表":
            location = replace(
                location,
                available_functions=(),
                plant_pool=(),
                mineral_pool=(),
                companion_pool=(),
            )
        excluded = (active.companion_id,) if active is not None else ()
        local = (
            self._companion.local_cultivators(
                location.location_name,
                exclude_companion_ids=excluded,
            )
            if location.companion_pool and current.space_type == "地表"
            else ()
        )
        space_name = ""
        if current.space_type != "地表":
            space_name = await self._sect.member_space_name(game_user_id, current.space_id)
        return CurrentPositionView(
            location=location,
            local_cultivators=local,
            active_companion=self._active_summary(active.companion_id) if active is not None else None,
            altitude_unit=self._world.altitude_unit,
            space_type=current.space_type,
            space_name=space_name,
        )

    async def nearby_overview(self, game_user_id: str) -> NearbyOverview:
        self._require_initialized()
        current, cultivators, locations = await asyncio.gather(
            self.current(game_user_id),
            self.nearby_cultivators(game_user_id),
            self.nearby_locations(game_user_id),
        )
        return NearbyOverview(
            current=current,
            visiting_cultivator_count=cultivators.visible_count,
            locations=locations.values,
        )

    async def nearby_enter(
        self, game_user_id: str, raw_message: str
    ) -> NearbyQueryResult:
        """解析附近根命令及其固定子命令。"""

        parts = str(raw_message or "").split()
        if not parts:
            return NearbyQueryResult(
                "overview", overview=await self.nearby_overview(game_user_id)
            )
        if parts == ["地点"]:
            return NearbyQueryResult(
                "locations", locations=await self.nearby_locations(game_user_id)
            )
        if parts == ["修士"]:
            page = await self.nearby_cultivators(game_user_id)
            return NearbyQueryResult("cultivators", cultivators=page)
        return NearbyQueryResult("error")

    async def nearby_cultivators(self, game_user_id: str) -> NearbyCultivatorPage:
        self._require_initialized()
        candidates, active = await asyncio.gather(
            self._location.nearby_players(game_user_id),
            self._companion.active(game_user_id),
        )
        user_ids = tuple(value.game_user_id for value in candidates.values)
        profiles, states, teams, sect_follows = await asyncio.gather(
            self._character.public_profiles(user_ids),
            self._player_state.public_many(user_ids),
            self._team.public_many(user_ids),
            self._sect.public_follow_many(user_ids),
        )
        profile_by_user = {value.game_user_id: value for value in profiles}
        state_by_user = {value.game_user_id: value for value in states}
        team_by_user = {value.game_user_id: value for value in teams}
        sect_follow_by_user = {value.game_user_id: value for value in sect_follows}
        visible: list[NearbyCultivatorView] = []
        for candidate in candidates.values:
            profile = profile_by_user.get(candidate.game_user_id)
            state = state_by_user.get(candidate.game_user_id)
            team = team_by_user.get(candidate.game_user_id)
            sect_follow = sect_follow_by_user.get(candidate.game_user_id)
            if profile is None or state is None or not state.appears_nearby:
                continue
            grouped = team is not None and team.grouped
            following = sect_follow is not None and sect_follow.following
            conflict = grouped and following
            visible.append(
                NearbyCultivatorView(
                    game_user_id=candidate.game_user_id,
                    name=profile.name,
                    gender=profile.gender,
                    realm_name=profile.realm_name,
                    level=profile.level,
                    states=state.names,
                    team_count=team.member_count if grouped and not conflict else 0,
                    sect_follow_count=sect_follow.member_count if following and sect_follow.leading and not conflict else 0,
                    follows_sect=following and not sect_follow.leading and not conflict,
                    fellowship_conflict=conflict,
                    direction=(
                        self._direction(candidates.origin.xy, candidate.xy)
                        if candidates.origin.space_type == "地表"
                        else ""
                    ),
                    distance_li=(
                        self._distance_li(candidate.distance_squared_meters)
                        if candidates.origin.space_type == "地表"
                        else None
                    ),
                )
            )
        truncated = candidates.candidate_limit_reached or (
            len(visible) > candidates.page_size
        )
        current = self._world.locate(LocationQuery(xy=candidates.origin.xy))
        local = (
            self._companion.local_cultivators(
                current.location_name,
                exclude_companion_ids=(active.companion_id,) if active else (),
            )
            if candidates.origin.space_type == "地表"
            and current.companion_pool
            else ()
        )
        return NearbyCultivatorPage(
            local_cultivators=local,
            active_companion=(
                self._active_summary(active.companion_id)
                if active is not None
                else None
            ),
            cultivators=tuple(visible[:candidates.page_size]),
            truncated=truncated,
            visible_count=min(len(visible), candidates.visible_limit),
            space_type=candidates.origin.space_type,
        )

    def _active_summary(self, companion_id: str) -> LocalCultivator:
        definition = self._companion.definition(companion_id)
        return LocalCultivator(
            definition.companion_id,
            definition.name,
            definition.gender,
            definition.description,
            definition.realm_id,
            definition.realm_name,
            definition.level,
        )

    async def inspect_companion(
        self, game_user_id: str, companion_id: str
    ) -> CompanionView | None:
        """按道侣编号或姓名取「我」名下的实例视图；没有实例就是没结交。

        实例的读法本身就带鉴权：它拿的是我的 user_id，问别人的道侣自然没有实例。
        """

        try:
            definition = self._companion.definition(companion_id)
            instance = await self._companion.instance(
                game_user_id, definition.companion_id
            )
        except CompanionError:
            return None
        if instance is None:
            return None
        momentum = self._companion.weapon_momentum(instance.weapon_id)
        return CompanionView(
            companion_id=definition.companion_id,
            name=definition.name,
            realm_name=definition.realm_name,
            level=instance.level,
            experience=instance.experience,
            attributes=instance.attributes,
            resources=instance.resources,
            weapon_name=instance.weapon_name,
            weapon_level=instance.weapon_level,
            weapon_experience=instance.weapon_experience,
            race=definition.race,
            picture=str(
                self._data.entity("道侣", definition.companion_id).get("图片") or ""
            ),
            weapon_momentum_tiers=(
                (momentum.initial_tier, momentum.max_tier) if momentum else None
            ),
        )

    async def inspect_cultivator(
        self, game_user_id: str, query: str
    ) -> CharacterPublicProfile | None:
        """按名字或用户编号在「附近」范围内解析一个人，取公开摘要。"""

        """只认附近可见的人：名字由附近的来往修士与本地修士共同解析，
        再向角色核心要公开摘要（它只回姓名、性别、境界、等级，不碰背包与修行槽）。"""
        wanted = str(query or "").strip()
        if not wanted:
            return None
        try:
            page = await self.nearby_cultivators(game_user_id)
        except LocationMissingError:
            if (await self._player_state.authorize(game_user_id, "仅未创建")).allowed:
                return None
            raise
        target = ""
        for view in page.cultivators:
            if wanted in (view.name, view.game_user_id):
                target = view.game_user_id
                break
        if not target:
            return None
        profiles = await self._character.public_profiles((target,))
        return profiles[0] if profiles else None

    async def nearby_locations(self, game_user_id: str) -> NearbyWorldLocations:
        self._require_initialized()
        current = await self._location.current(game_user_id)
        if current.space_type != "地表":
            return NearbyWorldLocations(())
        map_view = self._world.map_view()
        origin_altitude = self._world.locate(LocationQuery(xy=current.xy)).altitude
        values: list[tuple[int, object]] = []
        for location in map_view.locations:
            if location.xy == current.xy:
                continue
            dx = location.xy[0] - current.xy[0]
            dy = location.xy[1] - current.xy[1]
            horizontal_squared = (dx * dx + dy * dy) * map_view.cell_size_meters**2
            distance_squared = (
                horizontal_squared + (location.altitude - origin_altitude) ** 2
            )
            values.append((distance_squared, location))
        values.sort(key=lambda entry: (entry[0], entry[1].xy, entry[1].name))
        return NearbyWorldLocations(
            tuple(
                NearbyWorldLocation(
                    name=location.name,
                    region=location.region,
                    terrain=location.terrain,
                    functions=self._visible_functions(location.available_functions),
                    direction=self._direction(current.xy, location.xy),
                    distance_li=self._distance_li(distance_squared),
                )
                for distance_squared, location in values[: self._location_limit]
            )
        )

    def _direction(self, origin: tuple[int, int], target: tuple[int, int]) -> str:
        offset = (_sign(target[0] - origin[0]), _sign(target[1] - origin[1]))
        if offset == (0, 0):
            return ""
        return self._directions[offset]

    def _distance_li(self, distance_squared_meters: int) -> int:
        return self._world.rounded_distance_li(
            math.sqrt(distance_squared_meters), self._rounding_step,
        )

    def _visible_location(self, location: LocationView) -> LocationView:
        return replace(
            location,
            available_functions=self._visible_functions(location.available_functions),
        )

    def _validate_function_buttons(self, button_functions: frozenset[str]) -> None:
        """地点功能必须各有且只有一行按钮；缺按钮的功能不能静默消失。"""

        raw = self._data.dataset("世界字段定义").get("地点功能")
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
            raise JsonDataError("世界字段定义.地点功能 必须是字典列表")
        names: list[str] = []
        for item in raw:
            if not isinstance(item, Mapping):
                raise JsonDataError("世界字段定义.地点功能 只能包含对象")
            name = str(item.get("名称") or "").strip()
            if not name:
                raise JsonDataError("世界字段定义.地点功能 的名称不能为空")
            names.append(name)
        functions = set(names)
        missing = sorted(functions - set(button_functions))
        unknown = sorted(set(button_functions) - functions)
        if missing:
            raise JsonDataError(f"地点功能缺少位置按钮:{missing }")
        if unknown:
            raise JsonDataError(f"位置按钮引用了未登记地点功能:{unknown }")

    def _visible_functions(self, functions: Sequence[str]) -> tuple[str, ...]:
        return tuple(value for value in functions if value in self._function_actions)

    def _require_initialized(self) -> None:
        if not self._initialized:
            raise RuntimeError("位置查看玩法微服务尚未初始化")

    def _actions_for(
        self, page: str, *, surface: bool = True
    ) -> tuple[PositionAction, ...]:
        return tuple(
            render_action(template, {})
            for template in self._buttons
            if template.page == page
            and (not template.condition or (template.condition == "地表" and surface))
        )

    def _location_entry_actions(
        self, locations: Sequence[NearbyWorldLocation]
    ) -> tuple[PositionAction, ...]:
        result: list[PositionAction] = []
        entry_templates = tuple(
            template for template in self._buttons if template.page == "地点条目"
        )
        for index, location in enumerate(locations, start=1):
            for template in entry_templates:
                action = render_action(template, {"地点": location.name})
                result.append(
                    replace(action, action_id=f"{action.action_id}.{index}")
                )
        return tuple(result)


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


__all__ = ["PositionFeature"]
