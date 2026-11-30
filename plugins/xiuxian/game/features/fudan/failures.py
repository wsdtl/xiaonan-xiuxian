"""自动用药设置的具体错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.features.fudan.contracts import AutoMedicineSettingError
from plugins.xiuxian.game.failure import Failure


class MedicineFailure(AutoMedicineSettingError, Failure):
    REASON = ""

    def __init__(self) -> None:
        super().__init__(self.REASON)


class AlreadyTarget(MedicineFailure):
    REASON = "已是目标设置"

    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled
        super().__init__()

    def text(self) -> str:
        return f"自动用药已经{'开启' if self.enabled else '关闭'}."


class NoCompanion(MedicineFailure):
    REASON = "没有同行道侣"

    def text(self) -> str:
        return "当前没有同行道侣."


class MedicineRequestConflict(MedicineFailure):
    REASON = "请求冲突"

    def text(self) -> str:
        return "请求编号已经用于其他操作."


class MedicineStateChanged(MedicineFailure):
    REASON = "状态变化"

    def text(self) -> str:
        return "角色状态已经变化,请重试."


class NotCreated(MedicineFailure):
    REASON = "未建档"

    def text(self) -> str:
        return "尚未创建人物."


class MedicineUnknown(Failure):

    def text(self) -> str:
        return "暂时无法设置自动用药,请稍后再试."
