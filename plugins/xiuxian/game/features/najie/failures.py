"""纳戒失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure
from .contracts import NajieQueryError
from plugins.xiuxian.game.features.najie import NajieQueryError, NajieStateError


class NajieFailure(NajieQueryError, Failure):
    pass


class FormatError(NajieFailure):
    code = "najie_format"

    def text(self) -> str:
        return "写法:纳戒,纳戒 分类,纳戒 分类 页码."


class PageInvalid(NajieFailure):
    code = "najie_page_invalid"

    def text(self) -> str:
        return "纳戒页码必须是正整数."


class PageOutOfRange(NajieFailure):
    code = "najie_page_out_of_range"

    def __init__(self, category: str, page: int, total: int) -> None:
        self.category = category
        self.page = page
        self.total = total

    def text(self) -> str:
        return f"{self.category}没有第{self.page}页,共{self.total}页."


class CategoryMissing(NajieFailure):
    code = "najie_category_missing"

    def __init__(self, kind: str, category: str, query: str, candidates: object) -> None:
        self.kind = kind
        self.category = category
        self.query = query
        self.candidates = tuple(candidates or ())

    def text(self) -> str:
        owner = self.category or "纳戒"
        label = "大类" if self.kind == "未知大类" else ("分项" if self.category else "分类")
        line = f"{owner}中没有[{self.query or '空'}]这一类."
        if self.candidates:
            line += f" 可选{label}:{', '.join(str(name) for name in self.candidates)}."
        return line


class AssetUnavailable(NajieFailure):
    code = "najie_asset_unavailable"

    def text(self) -> str:
        return "纳戒数据暂时无法读取,请稍后再试."
