"""炼阵与只读阵法目录的模板字段。"""


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.lianzhen import FormationOverview, FormationPreview, FormationResult

from ...presentation import formation_stat_values, percentage_values
from .. import spirit_stone_unit


def overview_values(value: FormationOverview) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "当前页": value.page,
        "总页数": value.page_count,
        "分页": value.page_count > 1,
        "阵法": [
            {
                "名称": markdown_literal(entry.formation.name),
                "目录参数": entry.formation.formation_id,
            }
            for entry in value.entries
        ],
    }


def preview_values(value: FormationPreview) -> dict[str, object]:
    return {
        "设施": markdown_literal(value.facility.name) if value.facility else "",
        "名称": markdown_literal(value.formation.name),
        "品级": markdown_literal(value.grade_name),
        **formation_stat_values(value),
        "可炼制": value.can_form,
        "灵石消耗": value.spirit_stone_cost,
        "灵石单位": markdown_literal(spirit_stone_unit()),
        "材料节省": percentage_values(value.facility.material_saving_bp if value.facility else None),
        "阵核": [{"名称": markdown_literal(name)} for name in value.core_names],
        "三相材料": [
            {
                "分类": markdown_literal(row.category),
                "所需数量": row.required,
                "已选数量": row.selected,
                "缺少数量": row.missing,
            }
            for row in value.requirements
        ],
    }


def completed_values(value: FormationResult) -> dict[str, object]:
    preview = value.preview
    activation = value.treasure_activation
    return {
        "设施": markdown_literal(preview.facility.name) if preview.facility else "",
        "名称": markdown_literal(preview.formation.name),
        "品级": markdown_literal(preview.grade_name),
        "查看目标": preview.formation.formation_id,
        "炼制前数量": value.quantity_before,
        "炼制后数量": value.quantity_after,
        "灵宝": {
            "名称": markdown_literal(activation.name),
            "有增幅": activation.ratio is not None,
            "增幅百分比": round(activation.ratio * 100) if activation.ratio is not None else None,
            "材料": markdown_literal(activation.material),
            "历史说明": markdown_literal(activation.historical_summary),
        } if activation is not None else None,
    }
