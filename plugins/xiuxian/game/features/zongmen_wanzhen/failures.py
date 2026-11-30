"""万珍殿失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure
from plugins.xiuxian.game.features.presentation import ItemRefError


class WanzhenFailure(Failure):
    MESSAGE = ""

    def text(self) -> str:
        return self.MESSAGE


class LookupFailure(WanzhenFailure):
    def __init__(self, query: str, count: int, candidates: object) -> None:
        self.query = query
        self.count = count
        self.candidates = tuple(candidates or ())

    def _names(self) -> str:
        return ",".join(
            f"{getattr(candidate, 'grade', '')}{getattr(candidate, 'name', '')}"
            for candidate in self.candidates
        )


class MedicineMissing(LookupFailure):

    def text(self) -> str:
        return f"纳戒里没有[{self.query}]这味丹药."


class FormationMissing(LookupFailure):

    def text(self) -> str:
        return f"你的阵藏里没有[{self.query}]."


class EntryAmbiguous(LookupFailure):

    def text(self) -> str:
        return f"万珍殿里有{self.count}条[{self.query}]:{self._names()}.请补上品级(或灵宝名)再说一次."


class FormationAmbiguous(LookupFailure):

    def text(self) -> str:
        shown = ",".join(
            f"{getattr(candidate, 'grade', '')}{getattr(candidate, 'name', '')}"
            f"[{getattr(candidate, 'treasure', '')}]"
            if getattr(candidate, "treasure", "") else
            f"{getattr(candidate, 'grade', '')}{getattr(candidate, 'name', '')}"
            for candidate in self.candidates
        )
        return f"阵藏里有{self.count}条[{self.query}]:{shown}.请补上品级(或灵宝名)再说一次."


class QueryFormat(WanzhenFailure):
    MESSAGE = "写法:万珍殿 [类别] [页码]."


class DonateFormat(WanzhenFailure):
    MESSAGE = "写法:万珍殿 捐入 类别 内容 [数量]."


class IssueFormat(WanzhenFailure):
    MESSAGE = "写法:万珍殿 发放 目标 条目编号 [数量]."


class ClaimFormat(WanzhenFailure):
    MESSAGE = "写法:万珍殿 领取 条目 [数量]."


class PageInvalid(WanzhenFailure):
    MESSAGE = "页码必须是正整数."


class QuantityInvalid(WanzhenFailure):
    MESSAGE = "数量必须是正整数."


class CategoryInvalid(WanzhenFailure):
    MESSAGE = "万珍殿不支持该类别."


class ItemFormat(WanzhenFailure):
    MESSAGE = "物品写法有误,请核对名称,品级或编号."


class WanzhenRequestConflict(WanzhenFailure):
    MESSAGE = "此请求编号已用于其他操作或流转参数."


class NoSupply(WanzhenFailure):
    MESSAGE = "万珍殿中没有可发放物资."


class NoEntry(WanzhenFailure):
    MESSAGE = "万珍殿中没有该条目."


class QuantityShort(WanzhenFailure):
    MESSAGE = "万珍殿中的数量不足."


class WanzhenStateChanged(WanzhenFailure):
    MESSAGE = "宗门,人物或资产状态已经变化,请重试."


class ParkOnly(WanzhenFailure):
    MESSAGE = "只有在本宗芥子空间才能使用万珍殿."


class PermissionDenied(WanzhenFailure):
    MESSAGE = "只有宗主或长老可以发放或领取万珍殿物资."


class MembersOnly(WanzhenFailure):
    MESSAGE = "只能向本宗成员发放物资."


class ReceiverNotCreated(WanzhenFailure):
    MESSAGE = "接收者尚未创建人物."


class MedicineInvalid(WanzhenFailure):
    MESSAGE = "该物品不是丹药."


class ExtraGrade(WanzhenFailure):
    MESSAGE = "特殊丹药没有品级."


class HoldingShort(WanzhenFailure):
    MESSAGE = "持有的指定物资不足."


class FormationLimitOne(WanzhenFailure):
    MESSAGE = "每次只能流转一座阵法."


class FormationMismatch(WanzhenFailure):
    MESSAGE = "阵藏条目与指定阵法不一致."


class NotMember(WanzhenFailure):
    MESSAGE = "尚未加入宗门."


class StateLimited(WanzhenFailure):
    MESSAGE = "当前人物状态不满足操作条件."


class LawAmbiguous(WanzhenFailure):
    MESSAGE = "没有找到唯一的器律,请使用编号."


class MemberAmbiguous(WanzhenFailure):
    MESSAGE = "没有找到唯一的本宗成员,请核对姓名或编号."


class WanzhenUnknown(WanzhenFailure):
    MESSAGE = "暂时无法操作万珍殿,请稍后再试."
