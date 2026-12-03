"""交易玩法失败的具体错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import TradeConflictError, TradeError



class TradeFailure(TradeError, Failure):
    def __init__(self, **kwargs: object) -> None:
        super().__init__("")


class ShopUnavailable(TradeFailure):

    def text(self) -> str:
        return "本地没有商城."


class PurchaseSyntax(TradeFailure):

    def text(self) -> str:
        return "写法:购买 <品级><物品> [数量]."


class QuerySyntax(TradeFailure):

    def text(self) -> str:
        return "写法:当地商城 [类别] [页码]."


class PageInvalid(TradeFailure):

    def text(self) -> str:
        return "交易页码必须是正整数."


class CategoryMissing(TradeFailure):

    def __init__(self, subject: str) -> None:
        super().__init__(subject=subject)

    def text(self) -> str:
        return f"当前货架没有这一类商品:{self.subject}."


class QuantityInvalid(TradeFailure):

    def __init__(self, limit: int) -> None:
        super().__init__(limit=limit)

    def text(self) -> str:
        return f"单次购买数量必须在 1 至 {self.limit} 之间."


class GradeInvalid(TradeFailure):

    def text(self) -> str:
        return "请核对商品品级."


class ProductMissing(TradeFailure):

    def __init__(self, subject: str) -> None:
        super().__init__(subject=subject)

    def text(self) -> str:
        return f"当前货架未找到唯一商品[{self.subject}],请核对编号或品级."


class StonesInsufficient(TradeFailure):

    def __init__(self, available: int, required: int) -> None:
        super().__init__(available=available, required=required)

    def text(self) -> str:
        return f"灵石不足:现有 {self.available},需要 {self.required}."


class TradeRequestConflict(TradeConflictError, TradeFailure):

    def text(self) -> str:
        return "此请求已经用于其他操作,请重新发送购买命令."


class TradeStateChanged(TradeConflictError, TradeFailure):

    def text(self) -> str:
        return "购买所需状态已经变化,请重新发送购买命令."


class TradeUnknown(TradeFailure):

    def __init__(self, purchase: bool = False) -> None:
        self.purchase = purchase
        super().__init__()

    def text(self) -> str:
        return "暂时无法完成购买,请稍后再试." if self.purchase else "暂时无法查询当地商城,请稍后再试."
