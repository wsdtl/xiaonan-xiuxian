"""归元观洗根失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import XigenError


class WashFailure(XigenError, Failure):
    pass


class PlaceLimited(WashFailure):

    def __init__(self, medicine: str) -> None:
        self.medicine = medicine

    def text(self) -> str:
        return f"只有身在归元观才能使用{self.medicine}."


class MissingMedicine(WashFailure):

    def __init__(self, medicine: str) -> None:
        self.medicine = medicine

    def text(self) -> str:
        return f"纳戒中没有{self.medicine}."


class StateChanged(WashFailure):

    def text(self) -> str:
        return "人物或资产状态已变化,请重试."


class RequestConflict(WashFailure):

    def text(self) -> str:
        return "请求编号已经用于其他操作."


class WashUnknown(WashFailure):

    def text(self) -> str:
        return "暂时无法完成洗根,请稍后再试."


def failure_for(reason: str, medicine: str) -> WashFailure:
    if reason == "地点限制":
        return PlaceLimited(medicine)
    if reason == "缺少丹药":
        return MissingMedicine(medicine)
    if reason == "状态变化":
        return StateChanged()
    if reason == "请求冲突":
        return RequestConflict()
    return WashUnknown()
