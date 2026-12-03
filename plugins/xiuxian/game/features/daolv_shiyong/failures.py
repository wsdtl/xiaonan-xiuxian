"""道侣使用失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import DaolvShiyongError


class CompanionUseFailure(DaolvShiyongError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__("")

    def text(self) -> str:
        return self.MESSAGE


class Syntax(CompanionUseFailure):
    MESSAGE = "写法:道侣使用 <品级><物品> [孔位]. 例如:道侣使用 小还丹,道侣使用 青苔石乳 1."


class Unsupported(CompanionUseFailure):
    MESSAGE = "这件物品不能给道侣使用."


class ExtraGrade(CompanionUseFailure):
    MESSAGE = "器律不需要品级."


class ItemMissing(CompanionUseFailure):
    MESSAGE = "未找到物品,请核对名称或编号."


class ItemAmbiguous(CompanionUseFailure):
    MESSAGE = "有多个同名物品,请使用编号."


class NoCompanion(CompanionUseFailure):
    MESSAGE = "当前没有同行道侣."


class NoMedicine(CompanionUseFailure):
    MESSAGE = "纳戒中没有指定丹药,请核对品级."


class InvalidGrade(CompanionUseFailure):
    MESSAGE = "丹药品级无效,请核对品级."


class ResourceFull(CompanionUseFailure):
    MESSAGE = "道侣需要恢复的资源已满."


class NoLaw(CompanionUseFailure):
    MESSAGE = "器藏中没有该器律."


class InvalidSlot(CompanionUseFailure):
    MESSAGE = "道侣武器未开放该器律孔位."


class CompanionUseRequestConflict(CompanionUseFailure):
    MESSAGE = "请求编号已被占用,或道侣及资产状态已变化,请重新操作."


class CompanionUseUnknown(CompanionUseFailure):
    MESSAGE = "暂时无法完成道侣使用,请稍后再试."
