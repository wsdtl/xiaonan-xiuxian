"""交易玩法微服务的稳定公共契约。"""

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.core.trade import TradeOverview, TradePage

class TradeFeatureError(RuntimeError):
    """交易玩法无法完成请求。"""

    def __init__(
        self, message: str = "", *, code: str = "", subject: str = "",
        limit: int = 0, available: int = 0, required: int = 0,
    ) -> None:
        super().__init__(message or code)
        self.code = code
        self.subject = subject
        self.limit = limit
        self.available = available
        self.required = required


TradeKind = Literal["overview", "page"]


@dataclass(frozen=True)
class TradeQueryEntry:
    """一次交易查询根命令的结果；分支与页码由玩法判定。"""

    kind: TradeKind
    overview: TradeOverview | None = None
    page: TradePage | None = None


__all__ = ["TradeFeatureError", "TradeQueryEntry"]
