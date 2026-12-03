"""太素坊易形/化形失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import YixingError


class ShapeFailure(YixingError, Failure):
    pass


class PlaceLimited(ShapeFailure):

    def __init__(self, medicine: str) -> None:
        self.medicine = medicine

    def text(self) -> str:
        return f"只有身在太素坊才能使用{self.medicine}."


class MissingMedicine(ShapeFailure):

    def __init__(self, medicine: str) -> None:
        self.medicine = medicine

    def text(self) -> str:
        return f"纳戒中没有{self.medicine}."


class StateChanged(ShapeFailure):

    def text(self) -> str:
        return "人物或资产状态已变化,请重试."


class StateLimited(ShapeFailure):

    def text(self) -> str:
        return "当前人物状态不满足操作条件."


class RequestConflict(ShapeFailure):

    def text(self) -> str:
        return "请求编号已用于其他操作或参数."


class SameRace(ShapeFailure):

    def text(self) -> str:
        return "你已经是该种族."


class UnknownRace(ShapeFailure):

    def text(self) -> str:
        return "找不到该种族."


class MissingRace(ShapeFailure):

    def text(self) -> str:
        return "请填写目标种族."


class ShapeUnknown(ShapeFailure):

    def text(self) -> str:
        return "暂时无法完成操作,请稍后再试."


_CLASSES = {
    "状态变化": StateChanged,
    "状态限制": StateLimited,
    "请求冲突": RequestConflict,
    "种族相同": SameRace,
    "种族未知": UnknownRace,
    "缺少种族": MissingRace,
}


def failure_for(reason: str, medicine: str) -> ShapeFailure:
    if reason == "地点限制":
        return PlaceLimited(medicine)
    if reason == "缺少丹药":
        return MissingMedicine(medicine)
    return _CLASSES.get(reason, ShapeUnknown)()
