"""道侣结交的失败类：每个错误一个类，自己带字段和一行原因。"""

from __future__ import annotations

from collections.abc import Mapping

from plugins.xiuxian.game.failure import Failure
from .contracts import CompanionError, CompanionFarewellError, CompanionGiftError, CompanionInvitationError


class CompanionFailure(CompanionError, Failure):
    def text(self) -> str:
        return "暂时无法处理道侣操作,请稍后再试."


class MissingCompanion(CompanionFailure):

    def text(self) -> str:
        return "后面跟道侣的编号或名称."


class CompanionNotFound(CompanionFailure):

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"没有找到道侣[{self.name}]."


class GiftSyntax(CompanionFailure):

    def text(self) -> str:
        return "先写道侣,再写灵植名,可再补品级与数量."


class GiftQuantity(CompanionGiftError, CompanionFailure):

    def text(self) -> str:
        return "赠礼数量必须是正整数."


class GiftItemMissing(CompanionGiftError, CompanionFailure):

    def __init__(self, item: str) -> None:
        self.item = item

    def text(self) -> str:
        return f"没有找到灵植[{self.item}]."


class GiftItemAmbiguous(CompanionGiftError, CompanionFailure):

    def __init__(self, item: str, candidates: object) -> None:
        self.item = item
        self.candidates = tuple(candidates or ())

    def text(self) -> str:
        shown = ", ".join(
            f"{row.get('名称')}({row.get('编号')})"
            for row in self.candidates
        )
        return f"灵植[{self.item}]对应多个物品,请使用编号:{shown}."


class GiftGradeInvalid(CompanionGiftError, CompanionFailure):

    def __init__(self, grade: str) -> None:
        self.grade = grade

    def text(self) -> str:
        return f"没有找到品级[{self.grade}]."


class GiftItemNotInRing(CompanionGiftError, CompanionFailure):

    def __init__(self, item: str) -> None:
        self.item = item

    def text(self) -> str:
        return f"纳戒中没有灵植[{self.item}]."


class GiftGradeAmbiguous(CompanionGiftError, CompanionFailure):

    def __init__(self, item: str, options: object) -> None:
        self.item = item
        self.options = tuple(options or ())

    def text(self) -> str:
        return f"灵植[{self.item}]有多个品级,请指定:{', '.join(str(value) for value in self.options)}."


class CompanionRejected(CompanionGiftError, CompanionFailure):

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"{self.name}不愿收下这件物品."


class GiftStockShort(CompanionGiftError, CompanionFailure):

    def __init__(self, grade: str, item: str, current: int, needed: int) -> None:
        self.grade = grade
        self.item = item
        self.current = current
        self.needed = needed

    def text(self) -> str:
        return (
            f"纳戒中的{self.grade}{self.item}数量不足,"
            f"现有{self.current},需要{self.needed}."
        )


class CompanionAway(CompanionFailure):

    def __init__(self, name: str, location: str) -> None:
        self.name = name
        self.location = location

    def text(self) -> str:
        return f"{self.name}如今不在此处,可前往{self.location}寻访."


class InvitationAffectionLow(CompanionInvitationError, CompanionFailure):

    def __init__(self, current: str, threshold: str) -> None:
        self.current = current
        self.threshold = threshold

    def text(self) -> str:
        return f"当前好感{self.current},达到{self.threshold}后才能邀约."


class OtherCompanionActive(CompanionInvitationError, CompanionFailure):

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"{self.name}正在与你同行,请先暂别."


class FirstInvitationGenderMismatch(CompanionInvitationError, CompanionFailure):

    def text(self) -> str:
        return "首次邀约要求双方性别不同."


class AgainInvitationGenderMismatch(CompanionInvitationError, CompanionFailure):

    def text(self) -> str:
        return "再次邀约要求双方性别不同."


class NoCompanion(CompanionFarewellError, CompanionFailure):

    def text(self) -> str:
        return "当前没有同行道侣."


class FarewellTargetMismatch(CompanionFarewellError, CompanionFailure):

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"当前与你同行的是{self.name}."


class CompanionStateChanged(CompanionFailure):

    def text(self) -> str:
        return "道侣关系状态已经变化,请重新查看后再试."


class CompanionRequestConflict(CompanionFailure):

    def text(self) -> str:
        return "该请求已用于其他操作,请重新发起."


class CompanionUnknownFailure(CompanionFailure):

    def text(self) -> str:
        return "暂时无法处理道侣操作,请稍后再试."
