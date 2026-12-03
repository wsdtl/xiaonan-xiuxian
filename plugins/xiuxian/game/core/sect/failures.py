"""宗门事务失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import SectConflictError, SectError


class SectFailure(SectError, Failure):
    MESSAGE = ""

    def __init__(self, code: str = "") -> None:
        super().__init__(code)

    def text(self) -> str:
        return self.MESSAGE


class NameInvalid(SectConflictError, SectFailure):

    def __init__(self, minimum: int, maximum: int) -> None:
        super().__init__("name_invalid")
        self.minimum = minimum
        self.maximum = maximum

    def text(self) -> str:
        return f"宗门名称须为{self.minimum}至{self.maximum}个汉字,字母或数字."


class NameOccupied(SectFailure):
    MESSAGE = "这个宗门名称已经存在."


class EntranceOccupied(SectFailure):
    MESSAGE = "此处已经有其他宗门的园区入口(换个地点再立)."


class AlreadyMember(SectFailure):
    MESSAGE = "当前已经加入宗门."


class NotMember(SectFailure):
    MESSAGE = "当前尚未加入宗门."


class NotLeader(SectConflictError, SectFailure):
    def __init__(self) -> None:
        super().__init__("not_leader")

    MESSAGE = "只有宗主可以执行该操作."


class NotOfficer(SectConflictError, SectFailure):
    def __init__(self) -> None:
        super().__init__("not_officer")

    MESSAGE = "只有宗主或长老可以执行该操作."


class LeaderCannotLeave(SectFailure):
    MESSAGE = "宗主必须先转让宗主之位,或解散宗门."


class TargetMissing(SectFailure):
    MESSAGE = "请指定角色名或编号."


class TargetNotFound(SectFailure):
    MESSAGE = "同处修士中没有找到该角色."


class TargetAmbiguous(SectFailure):
    MESSAGE = "同处有多名同名修士,请改用编号."


class CannotInviteSelf(SectFailure):
    MESSAGE = "不能邀请自己加入宗门."


class NotSameLocation(SectFailure):
    MESSAGE = "只能邀请与你同处的修士."


class NotSurface(SectFailure):
    MESSAGE = "只能在地表开辟宗门空间."


class NotAtPark(SectFailure):
    MESSAGE = "只能在地表开辟宗门空间."


class NotInCave(SectFailure):
    MESSAGE = "当前不在本宗芥子空间."


class TargetBusy(SectFailure):
    MESSAGE = "对方当前无法加入宗门."


class TargetAlreadyMember(SectFailure):
    MESSAGE = "对方已经加入其他宗门."


class InvitationMissing(SectFailure):
    MESSAGE = "当前没有待处理的宗门邀请."


class InvitationExpired(SectFailure):
    MESSAGE = "这份宗门邀请已经失效."


class TargetNotMember(SectFailure):
    MESSAGE = "该修士不在你的宗门中."


class CannotRemoveLeader(SectFailure):
    MESSAGE = "不能对宗主执行该操作."


class TargetNotDisciple(SectFailure):
    MESSAGE = "只有本宗弟子可以被任命为长老."


class TargetNotElder(SectFailure):
    MESSAGE = "目标当前并非本宗长老."


class CannotTransferSelf(SectFailure):
    MESSAGE = "你已经是宗主."


class StorageNotEmpty(SectFailure):
    MESSAGE = "万珍殿中仍有宗门资产,不能解散宗门."


class SectChanged(SectConflictError, SectFailure):
    def __init__(self) -> None:
        super().__init__("sect_changed")

    MESSAGE = "宗门状态刚刚发生变化,请重新查看."


class ActorBusy(SectFailure):
    MESSAGE = "你当前无法执行该操作."


class PendingInvitationExists(SectFailure):
    MESSAGE = "已有待处理的宗门邀请."


class ElderMustBeRemovedFirst(SectFailure):
    MESSAGE = "请先卸任长老再执行该操作."
