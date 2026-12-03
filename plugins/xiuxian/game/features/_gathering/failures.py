"""采集失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure
from plugins.xiuxian.game.core.gathering import GatheringError

from .contracts import GatheringFeatureError, HerbGatheringFeatureError


class GatheringFailure(HerbGatheringFeatureError, GatheringFeatureError, GatheringError, Failure):
    def __init__(self, kind: str) -> None:
        self.kind = kind


class NotGathering(GatheringFailure):

    def text(self) -> str:
        return f"当前没有进行中的{self.kind}."


class LeaderSettles(GatheringFailure):

    def text(self) -> str:
        return f"本次{self.kind}由领队统一结束."


class LeaderStarts(GatheringFailure):

    def text(self) -> str:
        return f"当前正在跟随领队.领队可发起{self.kind},队员可发送[{self.kind}]查看进度."


class FellowsBusy(GatheringFailure):

    def text(self) -> str:
        return f"有同行成员当前无法{self.kind}."


class FellowsChanged(GatheringFailure):

    def text(self) -> str:
        return "同行状态刚刚发生变化,请重试."


class HostingControls(GatheringFailure):

    def text(self) -> str:
        return "当前活动由托管计划统一控制."


class FellowsAway(GatheringFailure):

    def text(self) -> str:
        return f"参与者需要处于同一位置才能{self.kind}."


class SpecialSpace(GatheringFailure):

    def text(self) -> str:
        return f"芥子空间内无法{self.kind}."


class NoResource(GatheringFailure):

    def text(self) -> str:
        return f"当前地形没有可供{self.kind}的资源."


class ActivityConflict(GatheringFailure):

    def text(self) -> str:
        return f"{self.kind}状态或请求发生冲突,请确认当前进度."


class GatheringUnknown(GatheringFailure):

    def text(self) -> str:
        return f"暂时无法完成{self.kind}操作,请稍后再试."
