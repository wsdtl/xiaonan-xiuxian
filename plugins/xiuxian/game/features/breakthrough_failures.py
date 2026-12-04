"""突破失败的本地错误类。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from plugins.xiuxian.game.failure import Failure

if TYPE_CHECKING:
    from plugins.xiuxian.game.core.asset import AssetService, InventoryStack


class BreakthroughFailure(Failure):
    def __init__(self) -> None:
        super().__init__("")


class FormatError(BreakthroughFailure):

    def text(self) -> str:
        return "请填写突破丹名称或编号."


class NotMaxLevel(BreakthroughFailure):

    def __init__(self, level: int | None, realm: str) -> None:
        self.level = level
        self.realm = realm

    def text(self) -> str:
        if self.level:
            return f"达到 {self.level} 级后才能突破{self.realm}."
        return "达到当前境界的最高等级后才能突破."


class MaximumRealm(BreakthroughFailure):

    def text(self) -> str:
        return "已至当前修行尽头."


class AlreadyBroken(BreakthroughFailure):

    def text(self) -> str:
        return "该境界已经完成突破."


class WrongMedicine(BreakthroughFailure):

    def text(self) -> str:
        return "该丹药不适用于下一境界."


class MedicineMissing(BreakthroughFailure):

    def text(self) -> str:
        return "找不到对应丹药,请核对名称或编号."


class MedicineNotInRing(BreakthroughFailure):

    def text(self) -> str:
        return "纳戒中没有这枚丹药."


class NoCompanion(BreakthroughFailure):

    def text(self) -> str:
        return "当前没有同行道侣."


class BreakthroughStateChanged(BreakthroughFailure):

    def text(self) -> str:
        return "人物,道侣或纳戒状态已经变化,请重试."


class BreakthroughRequestConflict(BreakthroughFailure):

    def text(self) -> str:
        return "此请求编号已用于其他操作或突破参数."


class BreakthroughUnknown(BreakthroughFailure):

    def text(self) -> str:
        return "暂时无法完成突破,请稍后再试."


def failure_for(reason: str, level: int | None, realm: str) -> BreakthroughFailure:
    if reason == "格式错误":
        return FormatError()
    if reason == "未满级":
        return NotMaxLevel(level, realm)
    if reason == "最高境界":
        return MaximumRealm()
    if reason == "已经突破":
        return AlreadyBroken()
    if reason == "丹药不符":
        return WrongMedicine()
    if reason == "丹药未找到":
        return MedicineMissing()
    if reason == "缺少丹药":
        return MedicineNotInRing()
    if reason == "无同行道侣":
        return NoCompanion()
    if reason == "状态变化":
        return BreakthroughStateChanged()
    if reason == "请求冲突":
        return BreakthroughRequestConflict()
    return BreakthroughUnknown()



async def lowest_inventory_stack(
    assets: AssetService, game_user_id: str, item_id: str
) -> InventoryStack:
    """取纳戒里该物品品级最低的一堆；没有就按「纳戒中没有这枚丹药」失败。

    道侣突破与任务培养突破都要这一步，逻辑只有一条，放这里共用。
    """

    stacks = await assets.inventory_stacks(game_user_id, item_id)
    if not stacks:
        raise MedicineNotInRing()
    return stacks[0]
