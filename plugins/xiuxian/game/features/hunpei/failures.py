"""生育/求子失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import HunpeiError


class BirthFailure(HunpeiError, Failure):
    MESSAGE = ""

    def text(self) -> str:
        return self.MESSAGE


class NotCreated(BirthFailure):
    MESSAGE = "请先创建人物."


class BirthRequestConflict(BirthFailure):
    MESSAGE = "请求编号已用于其他操作或求子意图."


class MissingTarget(BirthFailure):
    MESSAGE = "求子要写对方的名字."


class TargetAway(BirthFailure):
    MESSAGE = "附近没有这位修士."


class CannotChooseSelf(BirthFailure):
    MESSAGE = "不能向自己求子."


class ExistingRequest(BirthFailure):
    MESSAGE = "你已有一条求子请求还没被回应."


class BirthStateChanged(BirthFailure):
    MESSAGE = "双方状态或请求已经变化,请重试."


class NoRequest(BirthFailure):
    MESSAGE = "没有待处理的求子请求."


class RequestOwner(BirthFailure):
    MESSAGE = "这条求子请求不是发给你的."


class RequestHandled(BirthFailure):
    MESSAGE = "这份求子请求已经处理过."


class RequestExpired(BirthFailure):
    MESSAGE = "这份求子请求已经过期."


class RequestProcessing(BirthFailure):
    MESSAGE = "这份求子请求正在处理或已经处理过."


class GenealogyFull(BirthFailure):
    MESSAGE = "族谱编号空间已满."


class NoCompanion(BirthFailure):
    MESSAGE = "当前没有同行道侣."


class SelfLifeShort(BirthFailure):
    MESSAGE = "你寿元将尽,须先传位."


class CompanionLifeShort(BirthFailure):
    MESSAGE = "道侣寿元将尽."


class TargetLifeShort(BirthFailure):
    MESSAGE = "对方寿元将尽."


class BothLifeLimited(BirthFailure):
    MESSAGE = "双方须寿元未尽."


class TraitLimit(BirthFailure):

    def __init__(self, limit: int) -> None:
        self.limit = limit

    def text(self) -> str:
        return f"本代胎数已满({self.limit} 胎)."


class NoBirthMedicine(BirthFailure):
    MESSAGE = "没有足够的生育丹."


class PlaceLimited(BirthFailure):
    MESSAGE = "须在妇产科医院."


class TargetPlaceLimited(BirthFailure):
    MESSAGE = "对方须在妇产科医院."


class BothPlaceLimited(BirthFailure):
    MESSAGE = "双方须在妇产科医院."


class GenderLimited(BirthFailure):
    MESSAGE = "双方须为异性."


class BirthStateLimited(BirthFailure):
    MESSAGE = "当前人物状态不满足操作条件."


class BirthUnknown(BirthFailure):
    MESSAGE = "暂时无法完成操作,请稍后再试."


_CLASSES = {
    "未创建": NotCreated,
    "请求冲突": BirthRequestConflict,
    "缺少目标": MissingTarget,
    "目标不在附近": TargetAway,
    "不能选择自己": CannotChooseSelf,
    "已有请求": ExistingRequest,
    "状态变化": BirthStateChanged,
    "没有请求": NoRequest,
    "请求归属": RequestOwner,
    "请求已处理": RequestHandled,
    "请求过期": RequestExpired,
    "请求处理中": RequestProcessing,
    "族谱已满": GenealogyFull,
    "无同行道侣": NoCompanion,
    "自己寿元将尽": SelfLifeShort,
    "道侣寿元将尽": CompanionLifeShort,
    "对方寿元将尽": TargetLifeShort,
    "双方寿元限制": BothLifeLimited,
    "缺少生育丹": NoBirthMedicine,
    "地点限制": PlaceLimited,
    "对方地点限制": TargetPlaceLimited,
    "双方地点限制": BothPlaceLimited,
    "性别限制": GenderLimited,
    "状态限制": BirthStateLimited,
}


def failure_for(reason: str, limit: int) -> BirthFailure:
    if reason == "胎数已满":
        return TraitLimit(limit)
    return _CLASSES.get(reason, BirthUnknown)()
