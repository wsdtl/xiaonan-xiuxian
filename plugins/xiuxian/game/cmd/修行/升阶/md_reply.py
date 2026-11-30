"""升阶命令的 Markdown 分支渲染。"""

from __future__ import annotations


from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.presentation import ItemRef, format_item_ref
from plugins.xiuxian.game.features.shengjie import (
    CraftingPlan,
    MaterialPlanView,
    ShengjieError,
    ShengjieResult,
)


def upgraded_values(result: ShengjieResult) -> dict[str, object]:
    """投影升阶结果事实，固定标签与排版交给 Markdown 模板。"""

    return {
        "物品": markdown_literal(result.item_name),
        "数量": result.quantity,
        "来源品级": markdown_literal(result.source_grade_name),
        "目标品级": markdown_literal(result.target_grade_name),
        "总消耗": result.total_cost,
        "单件消耗": result.unit_cost,
        "升阶前灵石": result.spirit_stone_before,
        "升阶后灵石": result.spirit_stone_after,
    }


def plan_values(result: CraftingPlan | MaterialPlanView) -> dict[str, object]:
    plan = result.plan
    crafting = isinstance(result, CraftingPlan)
    steps = []
    for index, line in enumerate(plan.lines, start=1):
        reference = format_item_ref(ItemRef(item=line.item_id, grade=line.source_grade_id))
        steps.append({
            "序号": index,
            "物品": markdown_literal(line.item_name),
            "来源品级": markdown_literal(line.source_grade_name),
            "目标品级": markdown_literal(line.target_grade_name),
            "物品引用": reference,
            "目标品级编号": line.target_grade_id,
            "数量": line.quantity,
            "总消耗": line.total_cost,
        })
    return {
        "分类": markdown_literal(result.kind if crafting else result.category),
        "名称": markdown_literal(result.name if crafting else result.target_grade_name),
        "命令列表": steps,
        "总消耗": plan.total_cost,
        "升阶前灵石": plan.spirit_stone_before,
        "升阶后灵石": plan.spirit_stone_after,
        "缺料列表": [
            {"分类": markdown_literal(item.category), "数量": item.quantity}
            for item in plan.missing
        ],
        "后续炼制命令": (
            {
                "命令": result.kind,
                "物品指称": format_item_ref(ItemRef(item=result.item_id, grade=result.grade_id)),
                "批量": result.quantity > 1,
                "数量": result.quantity,
            }
            if crafting and plan.satisfiable else None
        ),
    }


def error_values(error: ShengjieError) -> dict[str, object]:
    from plugins.xiuxian.game.features.shengjie.failures import UpgradeFailure, UpgradeUnknown

    if isinstance(error, UpgradeFailure):
        return {"原因": error.text()}
    return {"原因": UpgradeUnknown().text()}


__all__ = ["error_values", "plan_values", "upgraded_values"]
