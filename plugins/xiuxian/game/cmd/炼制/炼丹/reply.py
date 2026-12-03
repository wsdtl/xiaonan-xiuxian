"""炼丹与炼丹目录共用的 Markdown 字段投影。"""


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.liandan import (
    AlchemyOverview,
    AlchemyPreview,
    AlchemyRecipeList,
    AlchemyResult,
)

from ...presentation import percentage_values


def overview_values(value: AlchemyOverview) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "分类列表": [
            {
                "分类": markdown_literal(category),
                "数量": count,
                "目录参数": category,
            }
            for category, count in value.category_counts
        ],
    }


def recipe_values(value: AlchemyRecipeList) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "分类": markdown_literal(value.category),
        "当前页": value.page,
        "总页数": value.page_count,
        "分页": value.page_count > 1,
        "丹方": [
            {
                "名称": markdown_literal(entry.recipe.medicine_name),
                "材料种数": len(entry.recipe.materials),
                "目录参数": entry.recipe.medicine_id,
            }
            for entry in value.entries
        ],
    }


def preview_values(
    value: AlchemyPreview, *, catalog: bool, spirit_stone_unit: str,
    minimum_grade_names: tuple[str, ...],
) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "名称": markdown_literal(value.recipe.medicine_name),
        "品级": markdown_literal(value.medicine_grade_name),
        "数量": value.quantity,
        "可炼制": value.can_refine,
        "灵石消耗": value.spirit_stone_cost,
        "灵石单位": markdown_literal(spirit_stone_unit),
        "材料节省": percentage_values(value.facility.material_saving_bp if value.facility else None),
        "材料": [
            {
                "名称": markdown_literal(material.name),
                "品级": markdown_literal(material.grade_name),
                "数量": material.quantity,
                "分类": markdown_literal(material.category),
                "关系": markdown_literal(material.relation),
                "查看目标": material.item_id,
            }
            for material in value.materials
        ],
        "目录": catalog,
        "所需材料": [
            {
                "分类": markdown_literal(str(row["类别"])),
                "品级": markdown_literal(grade_name),
                "数量": row["数量"],
            }
            for row, grade_name in zip(value.recipe.materials, minimum_grade_names, strict=True)
        ] if catalog else [],
        "缺少材料": [
            {
                "角色": markdown_literal(row.role),
                "要求": markdown_literal(row.requirement),
                "数量": row.quantity,
            }
            for row in value.missing_materials
        ],
    }


def completed_values(value: AlchemyResult) -> dict[str, object]:
    preview = value.preview
    activation = value.treasure_activation
    return {
        "设施": markdown_literal(preview.facility.name) if preview.facility else "",
        "名称": markdown_literal(preview.recipe.medicine_name),
        "品级": markdown_literal(preview.medicine_grade_name),
        "查看目标": preview.recipe.medicine_id,
        "炼制前数量": value.quantity_before,
        "炼制后数量": value.quantity_after,
        "灵宝": {
            "名称": markdown_literal(activation.name),
            "额外成丹": activation.extra_output,
            "返还数量": activation.returned_quantity,
            "返还品级": markdown_literal(activation.returned_grade),
            "返还名称": markdown_literal(activation.returned_name),
            "历史说明": markdown_literal(activation.historical_summary),
        } if activation is not None else None,
    }
