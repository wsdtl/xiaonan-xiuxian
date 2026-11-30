"""万珍殿列表和流转的模板字段。"""

from message.md_templates import markdown_literal
from plugins.xiuxian.game.features.zongmen_wanzhen import (
    WanzhenPage,
    WanzhenTransferResult,
    WanzhenUnknown,
)

from ...presentation import item_reference


def page_values(value: WanzhenPage) -> dict[str, object]:
    return {
        "分类": markdown_literal(value.category),
        "当前页": value.page,
        "总页数": value.page_count,
        "分页": value.page_count > 1,
        "总数": value.total_entries,
        "全部分类": value.category == "全部",
        "条目": [
            {
                "名称": markdown_literal(entry.name),
                "品级": markdown_literal(entry.grade_name or ""),
                "数量": entry.quantity,
                "灵宝": markdown_literal(value.treasure_names.get(entry.treasure_id, entry.treasure_id) or ""),
                "物品引用": item_reference(entry.content_id, entry.grade_id),
                "有实际投入": bool(entry.materials),
                "实际投入": [
                    {"名称": markdown_literal(key), "数量": amount}
                    for key, amount in entry.materials
                ],
            }
            for entry in value.entries
        ],
    }


def transferred_values(value: WanzhenTransferResult) -> dict[str, object]:
    return {
        "名称": markdown_literal(value.entry.name),
        "目标": markdown_literal(value.target_name),
        "数量": value.entry.quantity,
        "存入": value.action == "存入",
        "领取": value.action == "领取",
        "发放": value.action == "发放",
        "物品引用": item_reference(value.entry.content_id, value.entry.grade_id),
    }


def failure_values(error: object) -> dict[str, object]:
    if hasattr(error, "text"):
        return {"原因": error.text()}
    return {"原因": WanzhenUnknown().text()}
