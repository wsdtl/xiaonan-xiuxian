"""藏经阁失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import CangjingFeatureError


class LibraryFailure(CangjingFeatureError, Failure):
    pass


class BorrowSyntax(LibraryFailure):

    def text(self) -> str:
        return "写法:藏经阁 借阅 功法 [槽位]"


class BranchSyntax(LibraryFailure):

    def text(self) -> str:
        return "写法:藏经阁,藏经阁 页码,藏经阁 借阅 功法 [槽位]"


class PageInvalid(LibraryFailure):

    def text(self) -> str:
        return "藏经阁页码必须是正整数"


class SlotInvalid(LibraryFailure):

    def text(self) -> str:
        return "功法槽位必须是正整数"


class NoSlot(LibraryFailure):

    def text(self) -> str:
        return "没有可用的功法槽"


class TechniqueLookup(LibraryFailure):

    def __init__(self, query: str, candidates: object) -> None:
        self.query = query
        self.candidates = tuple(candidates or ())

    def text(self) -> str:
        if not self.candidates:
            return f"藏经阁中没有《{self.query}》."
        names = ";".join(
            f"{item.grade_name}{item.name}({item.content_id})"
            for item in self.candidates
        )
        return f"藏经阁有{len(self.candidates)}条名为《{self.query}》的功法,请按编号借阅:{names}."


class NotMember(LibraryFailure):

    def text(self) -> str:
        return "尚未加入宗门."


class ParkRestriction(LibraryFailure):

    def text(self) -> str:
        return "只有在本宗芥子空间才能使用藏经阁."


class StateLimited(LibraryFailure):

    def text(self) -> str:
        return "当前人物状态不满足借阅条件."


class LibraryStateChanged(LibraryFailure):

    def text(self) -> str:
        return "人物,宗门或功法状态已经变化,请重试."


class LibraryRequestConflict(LibraryFailure):

    def text(self) -> str:
        return "此请求编号已用于其他操作或借阅参数."


class SlotOverLimit(LibraryFailure):

    def text(self) -> str:
        return "该功法槽超出范围,请选择可用槽位."


class DuplicateTechnique(LibraryFailure):

    def text(self) -> str:
        return "功法不能重复装配同一内容."


class LibraryUnknown(LibraryFailure):

    def text(self) -> str:
        return "暂时无法使用藏经阁,请稍后再试."
