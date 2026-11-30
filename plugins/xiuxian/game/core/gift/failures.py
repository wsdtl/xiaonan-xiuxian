"""玩家赠送的具体错误类：抛出点即类型，命令直接捕获。"""

from __future__ import annotations

from plugins.xiuxian.game.core.gift.contracts import GiftError
from plugins.xiuxian.game.failure import Failure


class GiftFailure(GiftError, Failure):
    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)


class GiftSyntax(GiftFailure):

    def text(self) -> str:
        return "写法:赠送 玩家 <品级><物品> 数量."


class InvalidQuantity(GiftFailure):

    def text(self) -> str:
        return "请输入有效的正整数数量."


class ItemMissing(GiftFailure):

    def text(self) -> str:
        return "找不到该物品,请核对名称或编号."


class ItemAmbiguous(GiftFailure):

    def text(self) -> str:
        return "有多个同名物品,请使用物品编号."


class TargetMissing(GiftFailure):

    def text(self) -> str:
        return "找不到赠送目标,请核对姓名或用户编号."


class TargetAmbiguous(GiftFailure):

    def text(self) -> str:
        return "有多个同名玩家,请使用用户编号."


class GiftSelf(GiftFailure):

    def text(self) -> str:
        return "不能赠送给自己."


class CharacterMissing(GiftFailure):

    def text(self) -> str:
        return "赠送双方都必须已创建人物."


class DifferentPlaces(GiftFailure):

    def text(self) -> str:
        return "赠送双方必须处于同一位置."


class GiftRequestConflict(GiftFailure):

    def text(self) -> str:
        return "此请求编号已用于其他操作或赠送内容."


class QuantityLimit(GiftFailure):

    def __init__(self, maximum: int) -> None:
        super().__init__(maximum=maximum)

    def text(self) -> str:
        return f"赠送数量必须在 1 至 {self.maximum} 之间."


class StonesShort(GiftFailure):

    def __init__(self, available: int, required: int) -> None:
        super().__init__(available=available, required=required)

    def text(self) -> str:
        return f"灵石不足,现有 {self.available},需要 {self.required}."


class ItemShort(GiftFailure):

    def __init__(self, available: int, required: int) -> None:
        super().__init__(available=available, required=required)

    def text(self) -> str:
        return f"该品级的物品不足,现有 {self.available},需要 {self.required}."


class CategoryForbidden(GiftFailure):

    def text(self) -> str:
        return "该物品类别不允许玩家赠送."


class GradeMissing(GiftFailure):

    def text(self) -> str:
        return "赠送物品必须填写品级."


class GradeInvalid(GiftFailure):

    def text(self) -> str:
        return "物品品级无效,请核对品级."


class GiftAssetChanged(GiftFailure):

    def text(self) -> str:
        return "资产已经变化,请重试."


class GiftUnknown(GiftFailure):

    def text(self) -> str:
        return "暂时无法完成赠送,请稍后再试."
