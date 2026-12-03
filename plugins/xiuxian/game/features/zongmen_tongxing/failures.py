"""宗门同行失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import SectFollowFeatureError


class FollowFailure(SectFollowFeatureError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__("")

    def text(self) -> str:
        return self.MESSAGE


class NotMember(FollowFailure):
    MESSAGE = "当前尚未加入宗门."


class NotLeader(FollowFailure):
    MESSAGE = "只有宗主可以执行该操作."


class FollowNotStarted(FollowFailure):
    MESSAGE = "宗主尚未召集同行."


class FollowFull(FollowFailure):
    MESSAGE = "宗门同行人数已满."


class NotFollowing(FollowFailure):
    MESSAGE = "当前尚未同行."


class TargetNotFollowing(FollowFailure):
    MESSAGE = "目标不在同行中."


class TargetMissing(FollowFailure):
    MESSAGE = "请指定角色名或编号."


class TargetAmbiguous(FollowFailure):
    MESSAGE = "同处有多名同名修士,请改用编号."


class TargetNotFound(FollowFailure):
    MESSAGE = "同处修士中没有找到该角色."


class LeaderCannotLeave(FollowFailure):
    MESSAGE = "宗主不能离开同行."


class CannotRemoveLeader(FollowFailure):
    MESSAGE = "不能请离宗主."


class NotSameLocation(FollowFailure):
    MESSAGE = "只能与同处修士同行."


class ActorBusy(FollowFailure):
    MESSAGE = "人物状态受限."


class FellowshipConflict(FollowFailure):
    MESSAGE = "同行状态发生冲突,请重试."


class FollowUnknown(FollowFailure):
    MESSAGE = "宗门同行状态发生变化,请重新查看."


_CLASSES = {
    "not_member": NotMember,
    "not_leader": NotLeader,
    "follow_not_started": FollowNotStarted,
    "follow_full": FollowFull,
    "not_following": NotFollowing,
    "target_not_following": TargetNotFollowing,
    "target_missing": TargetMissing,
    "target_ambiguous": TargetAmbiguous,
    "target_not_found": TargetNotFound,
    "follow_leader_cannot_leave": LeaderCannotLeave,
    "cannot_remove_leader": CannotRemoveLeader,
    "not_same_location": NotSameLocation,
    "actor_busy": ActorBusy,
    "fellowship_conflict": FellowshipConflict,
}


def failure_for(code: str) -> FollowFailure:
    return _CLASSES.get(code, FollowUnknown)()
