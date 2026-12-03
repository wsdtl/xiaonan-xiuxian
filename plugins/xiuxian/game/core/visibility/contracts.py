"""网页可见性开关的稳定契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from plugins.xiuxian.game.failure import Failure


class VisibilityError(RuntimeError, Failure):
    """网页可见性开关无法完成。"""

    def __init__(self, reason: Literal["未建档", "状态变化", "请求冲突"]) -> None:
        super().__init__(reason)
        self.reason = reason

    def text(self) -> str:
        return {
            "未建档": "尚未创建人物.",
            "状态变化": "开关状态已经变化,请重试.",
            "请求冲突": "请求编号已经用于不同操作.",
        }[self.reason]


class VisibilityConflictError(VisibilityError):
    """请求编号已经用于其他操作。"""

    def __init__(self) -> None:
        super().__init__("请求冲突")


@dataclass(frozen=True)
class VisibilityScope:
    game_user_id: str
    name: str


__all__ = ["VisibilityConflictError", "VisibilityError", "VisibilityScope"]
