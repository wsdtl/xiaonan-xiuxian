"""血脉与传位失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import XuemaiError


class BloodlineFailure(XuemaiError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__("")

    def text(self) -> str:
        return self.MESSAGE


class NotCreated(BloodlineFailure):
    MESSAGE = "请先创建人物."


class BloodlineUnknown(BloodlineFailure):
    MESSAGE = "暂时无法查询族谱,请稍后再试."


class NewbornMissing(BloodlineFailure):
    MESSAGE = "没有这个新生儿."


class NewbornAmbiguous(BloodlineFailure):
    MESSAGE = "有多个同名的新生儿,请报编号."


class SuccessionRequestConflict(BloodlineFailure):
    MESSAGE = "此请求编号已用于其他操作或传位目标."


class SuccessionStateChanged(BloodlineFailure):
    MESSAGE = "人物或血脉已经变化,请重试."


class SuccessionStateLimited(BloodlineFailure):
    MESSAGE = "当前人物状态不满足传位条件."


class SuccessionUnknown(BloodlineFailure):
    MESSAGE = "暂时无法完成传位,请稍后再试."
