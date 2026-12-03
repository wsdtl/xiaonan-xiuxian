"""先天灵宝/灵宝谱失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import InnateTreasureFeatureError


class TreasureFailure(InnateTreasureFeatureError, Failure):
    pass


class PageInvalid(TreasureFailure):
    code = "page_invalid"

    def text(self) -> str:
        return "页码必须是正整数."


class PageOutOfRange(TreasureFailure):
    code = "page_out_of_range"

    def __init__(self, last_page: int) -> None:
        self.last_page = last_page

    def text(self) -> str:
        return f"页码超出范围,请输入 1 至 {self.last_page}."


class TreasureUnknown(TreasureFailure):
    code = "treasure_unknown"

    def text(self) -> str:
        return "暂时无法读取灵宝谱,请稍后再试."
