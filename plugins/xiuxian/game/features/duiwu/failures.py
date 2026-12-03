"""队伍失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import TeamFeatureError


class TeamFailure(TeamFeatureError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__("")

    def text(self) -> str:
        return self.MESSAGE


class MissingTarget(TeamFailure):
    MESSAGE = "请指定角色名或编号."


class TargetNotFound(TeamFailure):
    MESSAGE = "没有找到该角色."


class TargetAmbiguous(TeamFailure):
    MESSAGE = "有多名同名修士,请改用编号."


class CannotInviteSelf(TeamFailure):
    MESSAGE = "不能邀请自己加入队伍."


class CannotReachLeader(TeamFailure):
    MESSAGE = "无法抵达队长所在地,未加入队伍."


class TargetBusy(TeamFailure):
    MESSAGE = "对方当前无法加入队伍."


class ActorBusy(TeamFailure):
    MESSAGE = "有受影响成员正在活动或托管,当前不能调整队伍."


class NotGrouped(TeamFailure):
    MESSAGE = "当前未加入队伍."


class AlreadyGrouped(TeamFailure):
    MESSAGE = "当前已经在队伍中."


class TargetGrouped(TeamFailure):
    MESSAGE = "对方已经在队伍中."


class NotLeader(TeamFailure):
    MESSAGE = "只有队长可以执行该操作."


class TargetNotMember(TeamFailure):
    MESSAGE = "该修士不在你的队伍中."


class CannotRemoveLeader(TeamFailure):
    MESSAGE = "不能对队长执行该操作."


class CannotTransferSelf(TeamFailure):
    MESSAGE = "你已经是队长."


class TeamFull(TeamFailure):
    MESSAGE = "队伍人数已满."


class PendingInvitationExists(TeamFailure):
    MESSAGE = "对方已有待处理的队伍邀请."


class InvitationMissing(TeamFailure):
    MESSAGE = "当前没有待处理的队伍邀请."


class InvitationExpired(TeamFailure):
    MESSAGE = "这份队伍邀请已经失效."


class MemberCannotStart(TeamFailure):
    MESSAGE = "只有队长可以带队执行该行动."


class TeamChanged(TeamFailure):
    MESSAGE = "队伍状态刚刚发生变化,请重新查看."
