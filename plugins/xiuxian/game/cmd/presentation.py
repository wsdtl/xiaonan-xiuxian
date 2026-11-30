"""命令回复共用的轻量展示格式。

只管**消息**：看板页面的响应头与 JSON 失败回执住在 game/cmd/site.py，
这样任何 reply.py 导入本模块时都不会被拖上 fastapi。
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.presentation import ItemRef, format_item_ref

if TYPE_CHECKING:
    from plugins.xiuxian.game.core.formation import FormationAssessment, FormationPreview
    from plugins.xiuxian.game.core.innate_treasure import InnateTreasure
    from plugins.xiuxian.game.core.world import LocationView


def innate_treasure_values(treasure: InnateTreasure) -> dict[str, str]:
    """投影收藏、全谱和执掌回执共用的灵宝定义字段。"""
    return {
        "名称": markdown_literal(treasure.name),
        "查看目标": treasure.treasure_id,
        "权柄": markdown_literal(treasure.authority),
        "效果节点": markdown_literal(treasure.effect.node),
        "效果能力": markdown_literal(treasure.effect.ability),
    }


def race_values(name: str, number: str) -> dict[str, str]:
    """保留存档名称，只让已登记种族生成图鉴链接。"""
    return {
        "名称": markdown_literal(name),
        "种族编号": number,
    }


def item_reference(item_id: str, grade_id: str) -> str:
    """生成命令使用的正式物品引用，保留品级。"""
    return format_item_ref(ItemRef(item=item_id, grade=grade_id))


def surface_location_values(location: LocationView) -> dict[str, str]:
    """投影地表地点的名称、区域与地形，未命名地点由模板展示。"""
    return {
        "地点名称": markdown_literal(location.location_name),
        "区域": markdown_literal(location.region),
        "地形": markdown_literal(location.terrain),
    }


def location_coordinates_values(location: LocationView, altitude_unit: str) -> dict[str, str | int]:
    """为地表地点详情补入世界坐标和地势规则中的海拔单位。"""
    return {
        **surface_location_values(location),
        "横坐标": location.xy[0],
        "纵坐标": location.xy[1],
        "海拔": location.altitude,
        "海拔单位": markdown_literal(altitude_unit),
    }


def format_deadline(value: datetime) -> str:
    """按本地日期显示截止时间。"""
    local = value.astimezone()
    offset = (local.date() - datetime.now(local.tzinfo).date()).days
    if offset == 0:
        day = "今日"
    elif offset == 1:
        day = "明日"
    else:
        day = f"{local.month}月{local.day}日"
    return f"{day} {local:%H:%M}"


def span_seconds(start: datetime, end: datetime) -> int:
    return max(0, int((end - start).total_seconds()))


def format_duration(seconds: int) -> str:
    """格式化面板上的分钟和余秒。"""
    minutes, remainder = divmod(max(0, seconds), 60)
    if not minutes:
        return f"{remainder}秒"
    if not remainder:
        return f"{minutes}分钟"
    return f"{minutes}分{remainder}秒"


def percentage_values(basis_points: int | None) -> dict[str, int] | None:
    """把基点转换为模板可排版的百分数位。"""

    if basis_points is None:
        return None
    value = int(basis_points)
    return {
        "整数": value // 100,
        "十分位": (value % 100) // 10,
        "百分位": value % 10,
    }


def display_number(value: object) -> str:
    """数值显示：整数浮点去掉 .0，其余原样。"""

    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def recovery_bonus_values(ratio: float | None) -> dict[str, int] | None:
    """将实际恢复增幅换算为整数百分比，保留舍入后的零。"""
    return {"百分比": round(ratio * 100)} if ratio is not None else None


def formation_stat_values(value: FormationAssessment | FormationPreview) -> dict[str, str | int]:
    return {
        "承载": display_number(value.capacity),
        "冲击": display_number(value.impact),
        "节点": value.nodes,
        "传导": display_number(value.transmission),
    }


__all__ = [
    "format_deadline",
    "display_number",
    "format_duration",
    "formation_stat_values",
    "innate_treasure_values",
    "item_reference",
    "race_values",
    "percentage_values",
    "recovery_bonus_values",
    "span_seconds",
    "surface_location_values",
    "location_coordinates_values",
]
