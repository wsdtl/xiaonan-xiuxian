"""灵田/灵脉失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure


class ProductionFailure(Failure):
    def __init__(self, facility: str) -> None:
        self.facility = facility


class FormatError(ProductionFailure):

    def text(self) -> str:
        return f"可用操作:{self.facility},{self.facility} 开启,{self.facility} 收取,{self.facility} 选地形 [地形名],{self.facility} 清地形."


class NotStarted(ProductionFailure):

    def text(self) -> str:
        return f"{self.facility}尚未开启,请先发送[{self.facility} 开启]."


class AlreadyStarted(ProductionFailure):

    def text(self) -> str:
        return f"{self.facility}已经开启."


class NotMember(ProductionFailure):

    def text(self) -> str:
        return "尚未加入宗门."


class LeaderOnly(ProductionFailure):

    def text(self) -> str:
        return "只有宗主可以操作宗门资源."


class ParkOnly(ProductionFailure):

    def text(self) -> str:
        return "只有在本宗园区才能使用资源设施."


class StateLimited(ProductionFailure):

    def text(self) -> str:
        return f"当前人物状态无法操作{self.facility}."


class ProductionRequestConflict(ProductionFailure):

    def text(self) -> str:
        return "请求编号已经用于其他操作或生产参数."


class ProductionStateChanged(ProductionFailure):

    def text(self) -> str:
        return "宗门或资源状态已经变化,请重试."


class TerrainNotSelectable(ProductionFailure):

    def text(self) -> str:
        return f"{self.facility}无法选定地形."


class TerrainEmpty(ProductionFailure):

    def text(self) -> str:
        return "请填写地形名."


class TerrainUnknown(ProductionFailure):

    def text(self) -> str:
        return f"该地形不在{self.facility}的可选范围内."


class ProductionUnknown(ProductionFailure):

    def text(self) -> str:
        return "暂时无法操作宗门资源设施,请稍后再试."


_CLASSES = {
    "格式错误": FormatError,
    "尚未开启": NotStarted,
    "已经开启": AlreadyStarted,
    "未入宗门": NotMember,
    "宗主权限": LeaderOnly,
    "园区限制": ParkOnly,
    "状态限制": StateLimited,
    "请求冲突": ProductionRequestConflict,
    "状态变化": ProductionStateChanged,
    "地形不可选": TerrainNotSelectable,
    "地形为空": TerrainEmpty,
    "地形未知": TerrainUnknown,
}


def failure_for(reason: str, facility: str) -> ProductionFailure:
    return _CLASSES.get(reason, ProductionUnknown)(facility)
