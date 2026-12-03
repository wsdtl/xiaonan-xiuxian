"""探险失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import ExplorationFeatureError


class ExplorationFailure(ExplorationFeatureError, Failure):
    def __init__(self) -> None:
        super().__init__("")


class AlreadyArrived(ExplorationFailure):

    def __init__(self, location: str) -> None:
        self.location = location

    def text(self) -> str:
        return f"已抵达{self.location}."


class NoActiveExploration(ExplorationFailure):

    def text(self) -> str:
        return "当前没有进行中的探险."


class LeaderSettles(ExplorationFailure):

    def text(self) -> str:
        return "本次探险由领队统一结算."


class LeaderStarts(ExplorationFailure):

    def text(self) -> str:
        return "当前正在跟随领队.领队可发起探险,队员可发送[探险]查看进度."


class FellowsBusy(ExplorationFailure):

    def text(self) -> str:
        return "有同行成员当前无法探险."


class FellowsChanged(ExplorationFailure):

    def text(self) -> str:
        return "同行状态刚刚发生变化,请重试."


class TravelUnavailable(ExplorationFailure):

    def text(self) -> str:
        return "无法自动前往探险地点,请确认当前地点和同行状态."


class ActivityConflict(ExplorationFailure):

    def text(self) -> str:
        return "探险状态或请求发生冲突,请确认当前进度."


class ExplorationUnknown(ExplorationFailure):

    def text(self) -> str:
        return "暂时无法完成探险操作,请稍后再试."
