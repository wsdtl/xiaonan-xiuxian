"""装配台失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import AssemblyCodeError, ZhuangpeiFeatureError


class AssemblyFailure(ZhuangpeiFeatureError, Failure):
    MESSAGE = ""

    def __init__(self, detail: str = "", *, reason: str = "") -> None:
        super().__init__(detail, reason=reason)

    def text(self) -> str:
        return self.MESSAGE


class NotCreated(AssemblyFailure):
    MESSAGE = "请先创建人物."


class NotPublic(AssemblyFailure):

    def text(self) -> str:
        return "该清单未公开,请选择全池或其他公开用户."


class ReadUnknown(AssemblyFailure):
    MESSAGE = "暂时无法读取装配,请稍后再试."


class ImportFormat(AssemblyFailure):
    MESSAGE = "写法:导入装配 装配码."


class VersionUnsupported(AssemblyFailure):
    MESSAGE = "装配码版本不受支持,请重新导出."


class CodeInvalid(AssemblyFailure, AssemblyCodeError):
    MESSAGE = "装配码格式错误,过长或损坏,请重新复制."


class EntryMissing(AssemblyFailure):

    def text(self) -> str:
        return "找不到装配条目,请核对编号和品级."


class CategoryInvalid(AssemblyFailure):

    def text(self) -> str:
        return "请选择功法,真意或武器."


class GradeInvalid(AssemblyFailure):

    def text(self) -> str:
        return "请核对品级."


class EntryInvalid(AssemblyFailure):
    MESSAGE = "方案中的功法,真意或品级无效."


class SlotExceeded(AssemblyFailure):
    MESSAGE = "方案超出人物槽位上限."


class DuplicateEntry(AssemblyFailure):
    MESSAGE = "同一类别不能重复装配相同内容."


class NotHeld(AssemblyFailure):
    MESSAGE = "道藏里没有指定品级的功法或真意,请核对持有内容."


class StateLimited(AssemblyFailure):
    MESSAGE = "当前人物状态不满足导入条件."


class StateChanged(AssemblyFailure):
    MESSAGE = "人物或道藏已经变化,请重新导入."

    def __init__(self) -> None:
        super().__init__(self.MESSAGE, reason="状态变化")


class AssemblyRequestConflict(AssemblyFailure):
    MESSAGE = "此请求编号已用于其他操作或装配码."


class ImportUnknown(AssemblyFailure):
    MESSAGE = "暂时无法导入装配,请稍后再试."
