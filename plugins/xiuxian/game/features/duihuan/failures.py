"""兑换失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import DuihuanConflictError, DuihuanError


class ExchangeFailure(DuihuanError, DuihuanConflictError, Failure):
    def __init__(self) -> None:
        super().__init__("")


class ExchangeSyntax(ExchangeFailure):

    def text(self) -> str:
        return "兑换码须由 3 至 32 位字母或数字组成."


class CodeUnavailable(ExchangeFailure):

    def text(self) -> str:
        return "码无效或已使用."


class ExchangeRequestConflict(ExchangeFailure):

    def text(self) -> str:
        return "此请求编号已用于其他操作或兑换码."


class ExchangeStateChanged(ExchangeFailure):

    def text(self) -> str:
        return "人物或资产状态已变化,请重试."


class ExchangeUnknown(ExchangeFailure):

    def text(self) -> str:
        return "暂时无法兑换,请稍后再试."
