"""托管失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import HostingFeatureError


class HostingFailure(HostingFeatureError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__(self.code)

    def text(self) -> str:
        return self.MESSAGE


class NotLeader(HostingFailure):
    code = "not_leader"
    MESSAGE = "多人同行时,只有队长或宗主可以开启托管."


class FollowerCannotCancel(HostingFailure):
    code = "follower_cannot_cancel"
    MESSAGE = "当前由领队统一托管,只有领队可以取消."


class NotLeaderResume(HostingFailure):
    code = "not_leader_resume"
    MESSAGE = "多人托管只能由队长或宗主恢复."


class AlreadyHosting(HostingFailure):
    code = "already_hosting"
    MESSAGE = "当前已经处于托管状态."


class NotHosting(HostingFailure):
    code = "not_hosting"
    MESSAGE = "当前没有正在运行的托管计划."


class NotPaused(HostingFailure):
    code = "not_paused"
    MESSAGE = "当前托管没有暂停,不需要恢复."


class ParticipantBusy(HostingFailure):
    code = "participant_busy"
    MESSAGE = "同行成员中有人正在进行不允许开启托管的行动."


class FellowshipConflict(HostingFailure):
    code = "fellowship_conflict"
    MESSAGE = "队伍同行与宗门同行状态冲突,请先处理同行关系."


class FellowsChanged(HostingFailure):
    code = "fellows_changed"
    MESSAGE = "同行或托管状态刚刚发生变化,请重新操作."


class ExecutionConflict(HostingFailure):
    code = "execution_conflict"
    MESSAGE = "托管步骤正在执行或刚刚发生变化,请稍后查看状态."


class CancelConflict(HostingFailure):
    code = "cancel_conflict"
    MESSAGE = "托管刚刚完成或正在切换,请重新查看托管状态."


class UnknownActivity(HostingFailure):
    code = "unknown_activity"
    MESSAGE = "托管计划包含尚未开放的活动."


class TooFewActivities(HostingFailure):
    code = "too_few_activities"

    def __init__(self, limit: int) -> None:
        self.limit = limit

    def text(self) -> str:
        return f"托管计划至少需要 {self.limit} 个活动."


class TooManyActivities(HostingFailure):
    code = "too_many_activities"

    def __init__(self, limit: int) -> None:
        self.limit = limit

    def text(self) -> str:
        return f"单次托管计划最多包含 {self.limit} 个活动."


class InvalidUnits(HostingFailure):
    code = "invalid_units"
    MESSAGE = "本批单位数无效."


class NotEnoughUnits(HostingFailure):
    code = "not_enough_units"
    MESSAGE = "剩余活动数不足本批单位."


class HostingUnknown(HostingFailure):
    code = "hosting_unknown"
    MESSAGE = "同行或托管状态刚刚发生变化,请重新操作."


_CLASSES = {
    "member_cannot_start": NotLeader,
    "member_cannot_cancel": FollowerCannotCancel,
    "member_cannot_resume": NotLeaderResume,
    "already_hosting": AlreadyHosting,
    "not_hosting": NotHosting,
    "not_paused": NotPaused,
    "participant_busy": ParticipantBusy,
    "fellowship_conflict": FellowshipConflict,
    "group_changed": FellowsChanged,
    "request_conflict": ExecutionConflict,
    "cancel_conflict": CancelConflict,
    "unknown_activity": UnknownActivity,
    "batch_units_invalid": InvalidUnits,
    "too_many_units": NotEnoughUnits,
}


def failure_for(code: str, activity_limit: int | None) -> HostingFailure:
    if code == "too_few_activities":
        return TooFewActivities(activity_limit or 0)
    if code == "too_many_activities":
        return TooManyActivities(activity_limit or 0)
    return _CLASSES.get(code, HostingUnknown)()
