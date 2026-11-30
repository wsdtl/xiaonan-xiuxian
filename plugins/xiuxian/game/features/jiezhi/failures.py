"""进入/离开宗门空间失败的本地错误类。"""

from __future__ import annotations

from plugins.xiuxian.game.failure import Failure
from .contracts import JiezhiError
from plugins.xiuxian.game.features.jiezhi import JiezhiError


class SpaceFailure(JiezhiError, Failure):
    MESSAGE = ""

    def __init__(self) -> None:
        super().__init__("")

    def text(self) -> str:
        return self.MESSAGE


class NotMember(SpaceFailure):
    MESSAGE = "尚未加入宗门."


class NoSpace(SpaceFailure):
    MESSAGE = "当前没有可进入的宗门空间."


class OtherSectSpace(SpaceFailure):
    MESSAGE = "不能进入其他宗门的芥子空间."


class MemberNoPermission(SpaceFailure):
    MESSAGE = "请由队长带队进入宗门空间."


class SpaceMissing(SpaceFailure):
    MESSAGE = "宗门空间不存在或宗门已经解散."


class LeaveFailed(SpaceFailure):
    MESSAGE = "当前不在本宗芥子空间."


class FellowsBusy(SpaceFailure):
    MESSAGE = "同行中有人正在活动或托管,当前不能进出宗门空间."


class FellowsChanged(SpaceFailure):
    MESSAGE = "同行身份,权限或位置刚刚发生变化,请重新查看后操作."


class SpaceRequestConflict(SpaceFailure):
    MESSAGE = "请求编号已经用于其他操作."


class SpaceUnknown(SpaceFailure):
    MESSAGE = "当前无法处理宗门空间,请稍后重试."


_CLASSES = {
    "未入宗门": NotMember,
    "无空间": NoSpace,
    "他宗空间": OtherSectSpace,
    "队员无权限": MemberNoPermission,
    "空间不存在": SpaceMissing,
    "离开失败": LeaveFailed,
    "同行忙碌": FellowsBusy,
    "同行变化": FellowsChanged,
    "请求冲突": SpaceRequestConflict,
}


def failure_for(error: JiezhiError | None) -> SpaceFailure:
    code = error.code if error is not None else ""
    return _CLASSES.get(code, SpaceUnknown)()
