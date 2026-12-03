"""宗门公共资产的具体失败类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import SectAssetError


class SectAssetFailure(SectAssetError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__("")

    def text(self) -> str:
        return self.MESSAGE


class NoSupply(SectAssetFailure):
    MESSAGE = "万珍殿中没有可发放物资."


class NoEntry(SectAssetFailure):
    MESSAGE = "万珍殿中没有该条目."


class QuantityShort(SectAssetFailure):
    MESSAGE = "万珍殿中的数量不足."


class WanzhenRequestConflict(SectAssetFailure):
    MESSAGE = "此请求编号已用于其他操作或流转参数."


class WanzhenStateChanged(SectAssetFailure):
    MESSAGE = "宗门,人物或资产状态已经变化,请重试."


class ParkOnly(SectAssetFailure):
    MESSAGE = "只有在本宗芥子空间才能使用万珍殿."


class PermissionDenied(SectAssetFailure):
    MESSAGE = "只有宗主或长老可以发放或领取万珍殿物资."


class MembersOnly(SectAssetFailure):
    MESSAGE = "只能向本宗成员发放物资."


class ReceiverNotCreated(SectAssetFailure):
    MESSAGE = "接收者尚未创建人物."


class MedicineInvalid(SectAssetFailure):
    MESSAGE = "该物品不是丹药."


class ExtraGrade(SectAssetFailure):
    MESSAGE = "特殊丹药没有品级."


class HoldingShort(SectAssetFailure):
    MESSAGE = "持有的指定物资不足."


class FormationLimitOne(SectAssetFailure):
    MESSAGE = "每次只能流转一座阵法."


class FormationMismatch(SectAssetFailure):
    MESSAGE = "阵藏条目与指定阵法不一致."


class NotMember(SectAssetFailure):
    MESSAGE = "尚未加入宗门."


class StateLimited(SectAssetFailure):
    MESSAGE = "当前人物状态不满足操作条件."


class CategoryInvalid(SectAssetFailure):
    MESSAGE = "万珍殿不支持该类别."
