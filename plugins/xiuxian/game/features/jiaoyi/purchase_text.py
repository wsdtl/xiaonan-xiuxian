"""货架与聊天共用的购买目标语法。"""

from plugins.xiuxian.game.core.trade import TradeProduct
from plugins.xiuxian.game.item_reference import ItemRef, format_item_ref


def purchase_reference(product: TradeProduct) -> str:
    return format_item_ref(ItemRef(item=product.content_id, grade=product.grade_id))


def purchase_command(product: TradeProduct) -> str:
    return f"购买 {purchase_reference(product)}"
