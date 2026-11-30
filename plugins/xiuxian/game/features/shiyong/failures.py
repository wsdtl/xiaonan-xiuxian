"""使用失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure
from .contracts import UseError
from plugins.xiuxian.game.features.shiyong import UseError


class UseFailure(UseError, Failure):
    def __init__(self, subject: str = "") -> None:
        self.subject = subject


class UseSyntax(UseFailure):

    def text(self) -> str:
        return "写法:使用 <品级><物品> [位置]. 例如:使用 黄品荆棘 1."


class GradeMissing(UseFailure):

    def text(self) -> str:
        return "使用功法,真意,武器或器律时,请写品级."


class UnsupportedCategory(UseFailure):

    def text(self) -> str:
        return f"没有[{self.subject}]这一类可以装配.人物只能装配功法或真意."


class NoSlot(UseFailure):

    def text(self) -> str:
        return f"当前没有可用的{self.subject}位置."


class InvalidSlot(UseFailure):

    def text(self) -> str:
        return f"这个位置不可用:{self.subject}."


class UnknownItem(UseFailure):

    def text(self) -> str:
        return f"未找到编号或名称:{self.subject}."


class AmbiguousItem(UseFailure):

    def text(self) -> str:
        return "有多个同名物品,请使用编号."


class InvalidTarget(UseFailure):

    def text(self) -> str:
        return f"这个目标不可用:{self.subject}."


class ExtraPosition(UseFailure):

    def text(self) -> str:
        return "这件物品不需要位置."


class ExtraTarget(UseFailure):

    def text(self) -> str:
        return "这件物品不需要目标."


class MissingTarget(UseFailure):

    def text(self) -> str:
        return "请选择目标."


class MissingPosition(UseFailure):

    def text(self) -> str:
        return "请选择位置."


class InvalidSelection(UseFailure):

    def text(self) -> str:
        return "目标或位置不可用,请重新选择."


class NoMedicine(UseFailure):

    def text(self) -> str:
        return "纳戒中没有指定丹药,请核对品级."


class InvalidGrade(UseFailure):

    def text(self) -> str:
        return "丹药品级无效,请核对品级."


class ResourceFull(UseFailure):

    def text(self) -> str:
        return "人物需要恢复的资源已满."


class NoLaw(UseFailure):

    def text(self) -> str:
        return "器藏中没有该器律."


class UseRequestConflict(UseFailure):

    def text(self) -> str:
        return "请求编号已被占用,或人物及资产状态已变化,请重新操作."


class UseUnknown(UseFailure):

    def text(self) -> str:
        return "暂时无法使用这件物品,请稍后再试."
