"""夺元失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure


class SeizeFailure(Failure):
    pass


class FormatError(SeizeFailure):

    def text(self) -> str:
        return "只接受护契或离契.省略参数可查看预览."


class PlaceLimited(SeizeFailure):

    def text(self) -> str:
        return "只有身在铜雀台才能夺元."


class NoCompanion(SeizeFailure):

    def text(self) -> str:
        return "当前没有同行道侣."


class MissingMedicine(SeizeFailure):

    def __init__(self, medicine: str) -> None:
        self.medicine = medicine

    def text(self) -> str:
        return f"纳戒中没有{self.medicine}."


class StateLimited(SeizeFailure):

    def text(self) -> str:
        return "当前人物状态不满足夺元条件."


class StateChanged(SeizeFailure):

    def text(self) -> str:
        return "人物,道侣关系或纳戒已经变化,请重新预览."


class SeizeRequestConflict(SeizeFailure):

    def text(self) -> str:
        return "此请求编号已用于其他操作或夺元模式."


class SeizeUnknown(SeizeFailure):

    def text(self) -> str:
        return "暂时无法完成夺元,请稍后再试."
