"""交易查询与购买回执的 Markdown 字段和动作投影。"""

from __future__ import annotations


from message.md_templates import markdown_literal
from message import SendAction
from launch import logger
from launch.paths import public_url
from plugins.xiuxian.game.features.jiaoyi import (
    TradeError, TradeFailure, TradeOverview, TradePage, TradeProduct, TradePurchaseResult, TradeUnknown,
)
from plugins.xiuxian.game.features.presentation import ItemRef, format_item_ref


from ...actions import navigation_button_label, pagination_actions


def overview_values(result: TradeOverview) -> dict[str, object]:
    return {
        "地点": markdown_literal(result.location_name),
        "类别列表": [
            {
                "类别": markdown_literal(category.category),
                "数量": category.product_count,
            }
            for category in result.categories
        ],
    }


def overview_actions(result: TradeOverview) -> tuple[SendAction, ...]:
    return tuple(
        SendAction(
            f"trade.category.{index}",
            category.category,
            f"当地商城 {category.category}",
            behavior="callback",
            style="secondary",
        )
        for index, category in enumerate(result.categories, start=1)
    )


def _view_reference(product: TradeProduct) -> str:
    grade = "" if product.category == "武器" else product.grade_id
    return format_item_ref(ItemRef(item=product.content_id, grade=grade))


def purchase_command(product: TradeProduct) -> str:
    reference = format_item_ref(ItemRef(item=product.content_id, grade=product.grade_id))
    return f"购买 {reference}"


def page_values(result: TradePage) -> dict[str, object]:
    return {
        "地点": markdown_literal(result.location_name),
        "类别": markdown_literal(result.category),
        "商品总数": result.total_products,
        "当前页": result.page,
        "总页数": result.total_pages,
        "商品列表": [
            {
                "序号": index,
                "品级": markdown_literal(product.grade_name),
                "名称": markdown_literal(product.name),
                "单价": product.unit_price,
                "查看引用": _view_reference(product),
                "购买引用": format_item_ref(ItemRef(item=product.content_id, grade=product.grade_id)),
            }
            for index, product in enumerate(
                result.products,
                start=(result.page - 1) * result.page_size + 1,
            )
        ],
    }


def page_actions(result: TradePage) -> tuple[SendAction, ...]:
    pages = pagination_actions(
        "trade", f"当地商城 {result.category}", result.page, result.total_pages, style="secondary",
    )
    return (*pages, SendAction(
        "trade.home", navigation_button_label("商城"), "当地商城", style="secondary",
    ))


def failure_values(error: TradeError, *, purchase: bool = False) -> dict[str, object]:
    if isinstance(error, TradeFailure):
        return {"原因": error.text()}
    return {"原因": TradeUnknown(purchase).text()}


def purchased_values(result: TradePurchaseResult) -> dict[str, object]:
    """把购买结果整理成模板可直接渲染的字段，不做二次业务计算。"""

    product = result.product
    return {
        "品级": markdown_literal(product.grade_name),
        "名称": markdown_literal(product.name),
        "数量": result.quantity,
        "总价": result.total_price,
        "购后灵石": result.spirit_stones_after,
        "分类": markdown_literal(product.category),
        "存入位置": markdown_literal(product.delivery),
        "购买前数量": result.delivery_before,
        "购买后数量": result.delivery_after,
        "商品编号": product.content_id,
        "查看目标": product.content_id,
        "图片链接": public_url(product.picture) if product.picture else "",
    }


__all__ = [
    "failure_values",
    "overview_actions",
    "overview_values",
    "page_actions",
    "page_values",
    "purchase_command",
    "purchased_values",
]
