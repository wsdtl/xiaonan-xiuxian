"""宗门战失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import SectWarError


class SectWarFailure(SectWarError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__("")

    def text(self) -> str:
        return self.MESSAGE


class ActiveExists(SectWarFailure):
    MESSAGE = "当前已有未结束的宗门战."


class CannotAccept(SectWarFailure):
    MESSAGE = "当前没有可接受的战书."


class CannotReject(SectWarFailure):
    MESSAGE = "当前没有可拒绝的战书."


class CannotWithdraw(SectWarFailure):
    MESSAGE = "当前没有可撤回的战书."


class FollowRequired(SectWarFailure):
    MESSAGE = "需要宗门同行."


class FormationMissing(SectWarFailure):
    MESSAGE = "待战阵法不可用."


class NoActive(SectWarFailure):
    MESSAGE = "当前没有进行中的宗门战."


class NotEnded(SectWarFailure):
    MESSAGE = "尚未到结算时间."


class BookNotFound(SectWarFailure):
    MESSAGE = "战书不存在."


class NotMember(SectWarFailure):
    MESSAGE = "尚未加入宗门."


class NotParticipant(SectWarFailure):
    MESSAGE = "不是参战宗门."


class OfficerRequired(SectWarFailure):
    MESSAGE = "需要宗主权限."


class ParticipantLimit(SectWarFailure):
    MESSAGE = "参战人数超限."


class SectChanged(SectWarFailure):
    MESSAGE = "宗门状态已变化,请重新查看."


class TargetInvalid(SectWarFailure):
    MESSAGE = "目标宗门无效."


class ActorBusy(SectWarFailure):
    MESSAGE = "人物状态受限."


class RequestConflict(SectWarFailure):
    MESSAGE = "请求编号已用于其他操作."


class SectWarUnknown(SectWarFailure):
    MESSAGE = "宗门战操作暂时无法处理,请稍后再试."


_CLASSES = {
    "active_exists": ActiveExists,
    "cannot_accept": CannotAccept,
    "cannot_reject": CannotReject,
    "cannot_withdraw": CannotWithdraw,
    "follow_required": FollowRequired,
    "formation_missing": FormationMissing,
    "no_active": NoActive,
    "not_ended": NotEnded,
    "not_found": BookNotFound,
    "not_member": NotMember,
    "not_participant": NotParticipant,
    "officer_required": OfficerRequired,
    "participant_limit": ParticipantLimit,
    "sect_changed": SectChanged,
    "target_invalid": TargetInvalid,
    "actor_busy": ActorBusy,
    "request_conflict": RequestConflict,
}


def failure_for(code: str) -> SectWarFailure:
    return _CLASSES.get(code, SectWarUnknown)()
