"""炼器与只读器律目录的模板字段。"""

from collections.abc import Callable

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.lianqi import (
    ForgingLawList, ForgingMaterial, ForgingOverview, ForgingPreview, ForgingResult,
)

from ...presentation import percentage_values
from .. import grade_name, spirit_stone_unit


def overview_values(value: ForgingOverview) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "器阶列表": [
            {"器阶": markdown_literal(stage), "数量": count,
             "目录参数": stage}
            for stage, count in value.stage_counts
        ],
    }


def law_values(value: ForgingLawList) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "器阶": markdown_literal(value.stage),
        "器律": [
            {"名称": markdown_literal(entry.law.name),
             "目录参数": entry.law.law_id}
            for entry in value.entries
        ],
    }


def _material_values(material: ForgingMaterial) -> dict[str, object]:
    return {
        "名称": markdown_literal(material.name),
        "品级": markdown_literal(material.grade_name),
        "数量": material.quantity,
        "特性": markdown_literal(material.trait),
        "关系": markdown_literal(material.relation),
        "查看目标": material.item_id,
    }


def preview_values(
    value: ForgingPreview, *, catalog: bool, material_name: Callable[[str], str],
) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "名称": markdown_literal(value.law.name),
        "器阶": markdown_literal(value.law.stage),
        "数量": value.quantity,
        "可炼制": value.can_forge,
        "灵石消耗": value.spirit_stone_cost,
        "灵石单位": markdown_literal(spirit_stone_unit()),
        "材料节省": percentage_values(value.facility.material_saving_bp if value.facility else None),
        "兽宝": [_material_values(item) for item in value.beast_materials],
        "矿材": [_material_values(item) for item in value.mineral_materials],
        "目录": catalog,
        "所需材料": [
            {
                "名称": markdown_literal(material_name(item_id) if item_id else str(row["类别"])),
                "最低品级": markdown_literal(grade_name(row.get("最低品级"))),
                "数量": row["数量"],
            }
            for row in value.law.materials
            for item_id in (str(row.get("编号") or ""),)
        ] if catalog else [],
        "缺少材料": [
            {"分类": markdown_literal(row.category), "要求": markdown_literal(row.trait),
             "数量": row.quantity}
            for row in value.missing_materials
        ],
    }


def completed_values(value: ForgingResult) -> dict[str, object]:
    preview = value.preview
    activation = value.treasure_activation
    return {
        "设施": markdown_literal(preview.facility.name) if preview.facility else "",
        "名称": markdown_literal(preview.law.name),
        "查看目标": preview.law.law_id,
        "炼制前数量": value.quantity_before,
        "炼制后数量": value.quantity_after,
        "灵宝": {
            "名称": markdown_literal(activation.name),
            "返还材料": [
                {
                    "名称": markdown_literal(item.name),
                    "品级": markdown_literal(item.grade_name),
                    "数量": item.quantity,
                    "有前项": index > 0,
                }
                for index, item in enumerate(activation.refunds)
            ],
            "历史说明": markdown_literal(activation.historical_summary),
        } if activation is not None else None,
    }
