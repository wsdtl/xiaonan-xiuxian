"""位置与附近查询的 Markdown 展示字段。"""

from __future__ import annotations

from message.md_templates import markdown_literal
from plugins.xiuxian.game.core.companion import LocalCultivator
from plugins.xiuxian.game.features.weizhi import (
    CurrentPositionView, NearbyCultivatorPage, NearbyOverview, NearbyWorldLocations,
)

from ...presentation import location_coordinates_values, surface_location_values


def current_position_values(result: CurrentPositionView) -> dict[str, object]:
    location = result.location
    companion = result.active_companion
    return {
        "地表": result.space_type == "地表",
        **location_coordinates_values(location, result.altitude_unit),
        "空间类型": markdown_literal(result.space_type),
        "空间名称": markdown_literal(result.space_name),
        "本地修士人数": len(result.local_cultivators),
        "同行道侣": {
            "名称": markdown_literal(companion.name),
            "查看目标": companion.companion_id,
        } if companion is not None else None,
    }


def locations_values(result: NearbyWorldLocations) -> dict[str, object]:
    return {
        "地点数量": len(result.values),
        "地点列表": [
            {
                "序号": index,
                "名称": markdown_literal(location.name),
                "方向": markdown_literal(location.direction),
                "距离里数": location.distance_li,
                "同处": location.distance_li == 0,
                "区域": markdown_literal(location.region),
                "地形": markdown_literal(location.terrain),
                "开放功能": [
                    {
                        "名称": markdown_literal(name),
                        "有前项": position > 0,
                    }
                    for position, name in enumerate(location.functions)
                ],
            }
            for index, location in enumerate(result.values, start=1)
        ],
    }


def overview_values(result: NearbyOverview) -> dict[str, object]:
    position = result.current
    location = position.location
    return {
        **locations_values(NearbyWorldLocations(result.locations)),
        "地表": position.space_type == "地表",
        "本地修士人数": len(position.local_cultivators),
        "来往人数": result.visiting_cultivator_count,
        **surface_location_values(location),
    }


def cultivators_values(result: NearbyCultivatorPage) -> dict[str, object]:
    companion = result.active_companion
    return {
        "地表": result.space_type == "地表",
        "与你同行": _local_cultivator(companion) if companion is not None else None,
        "有本地修士": bool(result.local_cultivators),
        "本地修士": [_local_cultivator(value) for value in result.local_cultivators],
        "来往修士": [
            {
                "名称": markdown_literal(value.name),
                "境界": markdown_literal(value.realm_name),
                "等级": value.level,
                "性别": markdown_literal(value.gender),
                "状态": [
                    {"名称": markdown_literal(name), "有前项": index > 0}
                    for index, name in enumerate(value.states)
                ],
                "方向": markdown_literal(value.direction),
                "同行": {
                    "有前项": bool(value.states),
                    "队伍人数": value.team_count,
                    "宗门同行人数": value.sect_follow_count,
                    "随宗同行": value.follows_sect,
                    "同行状态冲突": value.fellowship_conflict,
                } if (value.team_count or value.sect_follow_count or value.follows_sect or value.fellowship_conflict) else None,
                "距离里数": value.distance_li,
                "同处": value.distance_li == 0,
            }
            for value in result.cultivators
        ],
        "名单已截断": result.truncated,
    }


def _local_cultivator(value: LocalCultivator) -> dict[str, object]:
    return {
        "名称": markdown_literal(value.name),
        "境界": markdown_literal(value.realm_name),
        "等级": value.level,
        "性别": markdown_literal(value.gender),
        "查看目标": value.companion_id,
    }
