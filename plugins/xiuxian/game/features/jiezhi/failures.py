"""进入/离开宗门空间失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure

from .contracts import JiezhiError


class SpaceFailure(JiezhiError, Failure):
    CODE = ""
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__(self.CODE)

    def text(self) -> str:
        return self.MESSAGE


class NotMember(SpaceFailure):
    CODE = "未入宗门"
    MESSAGE = "尚未加入宗门."


class NoSpace(SpaceFailure):
    CODE = "无空间"
    MESSAGE = "当前没有可进入的宗门空间."


class OtherSectSpace(SpaceFailure):
    CODE = "他宗空间"
    MESSAGE = "不能进入其他宗门的芥子空间."


class MemberNoPermission(SpaceFailure):
    CODE = "队员无权限"
    MESSAGE = "请由队长带队进入宗门空间."


class SpaceMissing(SpaceFailure):
    CODE = "空间不存在"
    MESSAGE = "宗门空间不存在或宗门已经解散."


class LeaveFailed(SpaceFailure):
    CODE = "离开失败"
    MESSAGE = "当前不在本宗芥子空间."


class FellowsBusy(SpaceFailure):
    CODE = "同行忙碌"
    MESSAGE = "同行中有人正在活动或托管,当前不能进出宗门空间."


class FellowsChanged(SpaceFailure):
    CODE = "同行变化"
    MESSAGE = "同行身份,权限或位置刚刚发生变化,请重新查看后操作."


class SpaceRequestConflict(SpaceFailure):
    CODE = "请求冲突"
    MESSAGE = "请求编号已经用于其他操作."


class SpaceUnknown(SpaceFailure):
    CODE = "其他失败"
    MESSAGE = "当前无法处理宗门空间,请稍后重试."


_CLASSES = {
    failure.CODE: failure
    for failure in (
        NotMember, NoSpace, OtherSectSpace, MemberNoPermission, SpaceMissing,
        LeaveFailed, FellowsBusy, FellowsChanged, SpaceRequestConflict, SpaceUnknown,
    )
}


def failure_for(error: JiezhiError | None) -> SpaceFailure:
    if isinstance(error, SpaceFailure):
        return error
    code = error.code if error is not None else ""
    return _CLASSES.get(code, SpaceUnknown)()
