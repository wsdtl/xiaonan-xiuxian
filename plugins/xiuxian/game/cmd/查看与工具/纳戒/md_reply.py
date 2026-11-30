"""纳戒清单页的 Markdown 分支渲染。"""

from __future__ import annotations


from ...actions import pagination_actions

from message import SendAction
from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.najie import (
    NajieEntry,
    NajieHome,
    NajiePage,
    NajieQueryError,
    NajieStateError,
)
from plugins.xiuxian.game.features.presentation import ItemRef, format_item_ref


def home_values(view: NajieHome) -> dict[str, object]:
    leaves = [leaf for category in view.categories for leaf in category.subcategories]
    return {
        "分类行": [
            {"分类列表": [
                {
                    "名称": markdown_literal(leaf.name),
                    "种类数": leaf.entry_count,
                    "总数量": leaf.total_quantity,
                    "数量不同": leaf.entry_count != leaf.total_quantity,
                    "分类参数": leaf.name,
                    "有前项": index > 0,
                }
                for index, leaf in enumerate(leaves[start:start + 2])
            ]}
            for start in range(0, len(leaves), 2)
        ],
    }


def page_actions(view: NajiePage) -> tuple[SendAction, ...]:
    return pagination_actions(
        "najie", f"纳戒 {view.subcategory}", view.page, view.total_pages, style="secondary",
    )


def _entry_commands(entry: NajieEntry) -> dict[str, str]:
    if len(entry.content_id) != 6 or not entry.content_id.isdigit():
        return {"命令": "", "使用命令": ""}
    grade = "" if entry.category == "武器" else entry.grade_id
    reference = format_item_ref(ItemRef(item=entry.content_id, grade=grade))
    command = f"查看 {reference}"
    if entry.category == "武器" and entry.instance_id:
        command = f"装备武器 {entry.instance_id}"
    return {
        "命令": command,
        "使用命令": f"使用 {reference}"
        if entry.category == "道藏" and entry.grade_id else "",
    }


def page_values(view: NajiePage) -> dict[str, object]:
    """投影纳戒事实，固定标签、单位和排版交给 Markdown 模板。"""

    multi_page = view.total_pages > 1
    return {
        "分类": markdown_literal(view.subcategory),
        "分页": multi_page,
        "当前页": view.page,
        "总页数": view.total_pages,
        "种类数": view.entry_count,
        "总数量": view.total_quantity,
        "本页起始": view.start_index if view.entries else 0,
        "本页结束": view.end_index if view.entries else 0,
        "条目": [
            {
                "序号": index,
                "品级": markdown_literal(entry.grade_name),
                "名称": markdown_literal(entry.name),
                **_entry_commands(entry),
                "武器": entry.category == "武器",
                "器阶": markdown_literal(entry.stage),
                "等级": entry.level,
                "显示数量": entry.category in {"基础物品", "器藏"} or entry.quantity > 1,
                "数量": entry.quantity,
                "已装备": bool(entry.equipped_slots),
                "装备槽位": [
                    {"名称": markdown_literal(name), "有前项": index > 0}
                    for index, name in enumerate(entry.equipped_slots)
                ],
                "有投入": entry.material_total is not None,
                "投入数量": entry.material_total or 0,
            }
            for index, entry in enumerate(view.entries, start=view.start_index)
        ],
    }


def failure_values(error: NajieQueryError | NajieStateError) -> dict[str, object]:
    from plugins.xiuxian.game.features.najie.failures import AssetUnavailable, NajieFailure

    if isinstance(error, NajieFailure):
        return {"原因": error.text()}
    return {"原因": AssetUnavailable().text()}


__all__ = ["failure_values", "home_values", "page_actions", "page_values"]
