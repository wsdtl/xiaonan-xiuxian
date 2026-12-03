"""闭关失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import RetreatFeatureError


class RetreatFailure(RetreatFeatureError, Failure):
    def __init__(self) -> None:
        super().__init__("")


class AlreadyArrived(RetreatFailure):
    code = "already_arrived"

    def __init__(self, location: str) -> None:
        self.location = location

    def text(self) -> str:
        return f"已抵达{self.location}."


class NotRetreating(RetreatFailure):
    code = "not_retreating"

    def text(self) -> str:
        return "当前没有进行中的闭关."


class LeaderExits(RetreatFailure):
    code = "leader_exits"

    def text(self) -> str:
        return "本次闭关由领队统一带领出关."


class LeaderStarts(RetreatFailure):
    code = "leader_starts"

    def text(self) -> str:
        return "当前正在跟随领队.领队可发起闭关,队员可发送[闭关]查看进度."


class FellowsBusy(RetreatFailure):
    code = "fellows_busy"

    def text(self) -> str:
        return "有同行成员当前无法闭关."


class FellowsChanged(RetreatFailure):
    code = "fellows_changed"

    def text(self) -> str:
        return "同行状态刚刚发生变化,请重试."


class TravelUnavailable(RetreatFailure):
    code = "travel_unavailable"

    def text(self) -> str:
        return "无法自动前往闭关地点,请确认当前地点和同行状态."


class ActivityConflict(RetreatFailure):
    code = "activity_conflict"

    def text(self) -> str:
        return "闭关状态或请求发生冲突,请确认当前进度."


class RetreatUnknown(RetreatFailure):
    code = "retreat_unknown"

    def text(self) -> str:
        return "暂时无法完成闭关操作,请稍后再试."
