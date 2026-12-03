"""切磋失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import DuelError


class DuelFailure(DuelError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__()

    def text(self) -> str:
        return self.MESSAGE


class MissingTarget(DuelFailure):
    MESSAGE = "请指定切磋目标."


class SelfTarget(DuelFailure):
    MESSAGE = "不能和自己切磋."


class TargetMissing(DuelFailure):
    MESSAGE = "没有找到这个玩家."


class DuelRequestConflict(DuelFailure):
    MESSAGE = "请求编号已经用于其他操作."


class RosterOverlap(DuelFailure):
    MESSAGE = "切磋双方不能包含同一玩家."


class TargetInvited(DuelFailure):
    MESSAGE = "目标已有待处理的切磋."


class AlreadyInvited(DuelFailure):
    MESSAGE = "你已有一条待处理的切磋."


class ReportUnavailable(DuelFailure):
    MESSAGE = "切磋已经接受,原战报暂不可用或已清理.本请求不会重新战斗."


class NoInvitation(DuelFailure):
    MESSAGE = "没有待处理的切磋.若你是队员,请由队长接受或拒绝."


class InvitedLeaderLimited(DuelFailure):
    MESSAGE = "只有目标队伍的队长或宗主可以接受或拒绝切磋."


class StarterLeaderLimited(DuelFailure):
    MESSAGE = "只有队长或宗主可以代表同行编组发起切磋."


class FellowshipConflict(DuelFailure):
    MESSAGE = "队伍同行与宗门同行不能同时存在."


class RosterChanged(DuelFailure):
    MESSAGE = "参战名单或领队已经变化,请重新邀约."


class NoWithdrawableInvitation(DuelFailure):
    MESSAGE = "没有可撤回的切磋."


class DuelStateChanged(DuelFailure):
    MESSAGE = "切磋参与者或状态已经变化,请重试."

    def __init__(self) -> None:
        DuelError.__init__(self, reason="状态变化")


class InvalidRoster(DuelFailure):
    MESSAGE = "切磋参战玩家数量或名单无效."


class ParticipantBusy(DuelFailure):

    def __init__(self, participant: str) -> None:
        self.participant = participant
        super().__init__(participant=participant)

    def text(self) -> str:
        shown = self.participant or "有参与用户"
        return f"{shown}当前不能切磋."


class DuelUnknown(DuelFailure):
    MESSAGE = "暂时无法完成切磋操作,请稍后再试."
