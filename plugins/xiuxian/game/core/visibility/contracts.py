"""网页可见性开关的稳定契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class VisibilityError(RuntimeError):
    """网页可见性开关无法完成。"""

    def __init__(self, reason: Literal["未建档", "状态变化", "请求冲突"]) -> None:
        super().__init__(reason)
        self.reason = reason

class VisibilityConflictError(VisibilityError):
    """请求编号已经用于其他操作。"""

    def __init__(self) -> None:
        super().__init__("请求冲突")


@dataclass(frozen=True)
class VisibilityScope:
    game_user_id: str
    name: str


__all__ = ["VisibilityConflictError", "VisibilityError", "VisibilityScope"]
