"""创建人物结果的 Markdown 字段。"""

from __future__ import annotations


from plugins.xiuxian.game.features.chuangjian_renwu import CreateCharacterResult
from message.md_templates import markdown_literal


def created_values(result: CreateCharacterResult) -> dict[str, object]:
    return {
        "姓名": markdown_literal(result.name),
        "性别": markdown_literal(result.gender),
        "种族": markdown_literal(result.race),
        "境界": markdown_literal(result.realm_name),
        "等级": result.level,
        "出生地": markdown_literal(result.location_name),
        "区域": markdown_literal(result.region),
        "地形": markdown_literal(result.terrain),
        "横坐标": result.xy[0],
        "纵坐标": result.xy[1],
        "海拔": result.altitude,
        "海拔单位": markdown_literal(result.altitude_unit),
        "初始物资": [
            {"序号": index, "品级": markdown_literal(grade), "名称": markdown_literal(item_name), "数量": quantity}
            for index, (item_name, grade, quantity) in enumerate(
                result.initial_items, start=1
            )
        ],
    }


__all__ = ["created_values"]
