"""升阶命令回复构造。"""

from __future__ import annotations

from collections.abc import Mapping

from message import DocumentMessage, M

from ...presentation import error_document

from game.features.shengjie import CraftingPlan, MaterialPlanView, ShengjieResult


def _display_text(copy: Mapping[str, str], key: str) -> str:
    return str(copy.get(key) or key)


def upgraded(copy: Mapping[str, str], value: ShengjieResult) -> DocumentMessage:
    builder = (
        M.document()
        .section(_display_text(copy, "标题"), icon="game.box")
        .row(
            (
                _display_text(copy, "物品"),
                M.command(value.item_name, f"查看 {value .item_name }"),
            ),
            (_display_text(copy, "数量"), str(value.quantity)),
        )
        .row(
            (_display_text(copy, "来源"), f"{value .source_grade_name }"),
            (
                _display_text(copy, "目标"),
                M.text(value.target_grade_name, tone="positive"),
            ),
        )
        .section(_display_text(copy, "消耗"), icon="game.herb")
        .line(f"{value .total_cost } 黄品灵石（单件 {value .unit_cost }）")
        .field(
            _display_text(copy, "灵石"),
            f"{value .spirit_stone_after }（原 {value .spirit_stone_before }）",
        )
        .small(_display_text(copy, "成功"))
    )
    return builder.build()


def plan(
    copy: Mapping[str, str],
    value: CraftingPlan | MaterialPlanView,
) -> DocumentMessage:
    plan_value = value.plan
    title = _display_text(copy, "方案")
    if isinstance(value, CraftingPlan):
        subtitle = f"{value .kind } · {value .name }"
    else:
        subtitle = f"{value .category } · {value .target_grade_name }"
    builder = M.document().section(title, icon="game.spark").line(subtitle)
    if not plan_value.lines:
        builder.line(_display_text(copy, "无需"))
    else:
        builder.section(_display_text(copy, "执行"), icon="game.bag")
        for index, line in enumerate(plan_value.lines, start=1):
            command = (
                f"升阶 {line .source_grade_name }{line .item_name } "
                f"{line .target_grade_name } {line .quantity }"
            )
            builder.item(
                index,
                M.command(command, command),
                f" × {line .quantity } · {line .total_cost } 黄品",
            )
    builder.field(
        _display_text(copy, "合计"),
        f"{plan_value .total_cost } 黄品（余额 {plan_value .spirit_stone_before } → "
        f"{plan_value .spirit_stone_after }）",
    )
    if plan_value.missing:
        builder.section(_display_text(copy, "缺料"), icon="game.pin_doc")
        for index, missing in enumerate(plan_value.missing, start=1):
            builder.item(
                index,
                f"{missing .category } · {missing .quantity } 件",
            )
    if isinstance(value, CraftingPlan) and plan_value.satisfiable:
        builder.small(f"{_display_text (copy ,'然后')}：{value .craft_command }")
    builder.small(_display_text(copy, "页脚"))
    return builder.build()


def error(
    copy: Mapping[str, str],
    message: str,
    command: str,
    *,
    title: str = "",
) -> DocumentMessage:
    return error_document(
        title or _display_text(copy, "标题"),
        "game.pin_doc",
        "失败",
        message,
        hint=command if command and command not in message else "",
    )


__all__ = ["error", "plan", "upgraded"]
