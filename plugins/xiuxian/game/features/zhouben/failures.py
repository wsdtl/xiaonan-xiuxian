"""周本的玩家可见失败。"""
from plugins.xiuxian.game.failure import Failure


class WeeklyError(ValueError, Failure):
    def text(self) -> str:
        return str(self)


def action_group_failure(code: str) -> WeeklyError:
    return WeeklyError({
        "member_cannot_start": "请由当前行动组领队开启.",
        "member_busy": "有参与用户当前无法行动.",
        "fellowship_conflict": "普通队伍和宗门同行状态冲突.",
    }.get(code, "行动组有变化,请重试."))
