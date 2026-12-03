"""补天失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import ButianError


class MendFailure(ButianError, Failure):
    pass


class FormatError(MendFailure):

    def text(self) -> str:
        return "写法:补天 人物或道侣 同境界 单属性突破丹编号."


class InvalidTarget(MendFailure):

    def text(self) -> str:
        return "补天目标只能是人物或道侣."


class MissingRealm(MendFailure):

    def text(self) -> str:
        return "必须指定要补正的境界."


class SourceMismatch(MendFailure):

    def text(self) -> str:
        return "请指定同境界的单属性突破丹."


class MedicineMissing(MendFailure):

    def text(self) -> str:
        return "找不到唯一的丹药,请核对名称或编号."


class RealmMismatch(MendFailure):

    def __init__(self, realm: str) -> None:
        self.realm = realm

    def text(self) -> str:
        return f"当前可补正的突破节点是{self.realm}."


class MissingMedicine(MendFailure):

    def __init__(self, medicine: str) -> None:
        self.medicine = medicine

    def text(self) -> str:
        return f"纳戒中没有{self.medicine}."


class PlaceLimited(MendFailure):

    def text(self) -> str:
        return "只有身在裂天原才能使用补天丹."


class StateChanged(MendFailure):

    def text(self) -> str:
        return "人物,道侣或资产状态已变化,请重试."


class NoCompanion(MendFailure):

    def text(self) -> str:
        return "当前没有同行道侣."


class MissingNode(MendFailure):

    def text(self) -> str:
        return "当前境界没有可补正的突破节点."


class AlreadyCorrected(MendFailure):

    def text(self) -> str:
        return "当前突破节点已经补正."


class NotPureBreakthrough(MendFailure):

    def text(self) -> str:
        return "只有纯突破节点可以补正."


class MendRequestConflict(MendFailure):

    def text(self) -> str:
        return "请求编号已用于其他操作或补天参数."


class MendUnknown(MendFailure):

    def text(self) -> str:
        return "暂时无法完成补天,请稍后再试."


def failure_for(reason: str, realm: str, medicine: str) -> MendFailure:
    if reason == "格式错误":
        return FormatError()
    if reason == "目标无效":
        return InvalidTarget()
    if reason == "缺少境界":
        return MissingRealm()
    if reason == "来源不符":
        return SourceMismatch()
    if reason == "丹药未找到":
        return MedicineMissing()
    if reason == "境界不符":
        return RealmMismatch(realm)
    if reason == "缺少丹药":
        return MissingMedicine(medicine)
    if reason == "地点限制":
        return PlaceLimited()
    if reason == "状态变化":
        return StateChanged()
    if reason == "无同行道侣":
        return NoCompanion()
    if reason == "缺少节点":
        return MissingNode()
    if reason == "已经补正":
        return AlreadyCorrected()
    if reason == "非纯突破":
        return NotPureBreakthrough()
    if reason == "请求冲突":
        return MendRequestConflict()
    return MendUnknown()
