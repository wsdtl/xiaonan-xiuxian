"""升品失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import ShengpinError


class UpgradeFailure(ShengpinError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__()

    def text(self) -> str:
        return self.MESSAGE


class Syntax(UpgradeFailure):
    MESSAGE = "写法:升品 〈来源品级〉〈物品〉 〈目标品级〉 [数量]"


class QuantitySyntax(UpgradeFailure):
    MESSAGE = "数量必须是正整数"


class SourceSyntax(UpgradeFailure):
    MESSAGE = "写法:升品要带来源品级,例如:升品 黄品岩露黄精 圣品"


class StockChanged(UpgradeFailure):
    MESSAGE = "库存已经变化,请重新升品"


class MissingBase(UpgradeFailure):
    MESSAGE = "缺少基础物品"


class BaseNotFound(UpgradeFailure):

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"未找到基础物品:{self.name}"


class BaseAmbiguous(UpgradeFailure):

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"同名基础物品不止一个:{self.name}"


class MissingTargetGrade(UpgradeFailure):
    MESSAGE = "缺少目标品级"


class UnknownTargetGrade(UpgradeFailure):

    def __init__(self, name: str) -> None:
        self.name = name

    def text(self) -> str:
        return f"未知目标品级:{self.name}"


class RequestConflict(UpgradeFailure):
    MESSAGE = "请求编号已经用于其他操作"


class UpgradeRequestConflict(UpgradeFailure):
    MESSAGE = "请求编号已经用于其他升品"


class PlanSyntax(UpgradeFailure):
    MESSAGE = "写法:升品方案 炼丹|炼器 〈名称〉 [数量],或 升品方案 炼阵 〈品级〉〈阵法名〉 [1],或 升品方案 灵植|灵矿|兽宝 [编号] 〈目标品级〉 [数量]"


class PlanCategorySyntax(UpgradeFailure):
    MESSAGE = "写法:升品方案 炼丹|炼器 〈名称〉 [数量];炼阵 〈品级〉〈阵法名〉 [1]"


class PlanMaterialSyntax(UpgradeFailure):
    MESSAGE = "写法:升品方案 灵植|灵矿|兽宝 [编号] 〈目标品级〉 [数量]"


class PlanUnsupported(UpgradeFailure):
    MESSAGE = "升品方案目前支持炼丹,炼器,炼阵,灵植,灵矿,兽宝"


class FormationSyntax(UpgradeFailure):
    MESSAGE = "阵法要带品级,例如:升品方案 炼阵 黄品叠翠盘根阵"


class FormationCount(UpgradeFailure):
    MESSAGE = "炼阵方案每次只支持1座,请省略数量或填写1"


class UpgradeUnknown(UpgradeFailure):
    MESSAGE = "暂时无法完成升品,请稍后再试."
