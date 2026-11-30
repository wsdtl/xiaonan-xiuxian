"""道侣使用的稳定请求与结果。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


class DaolvShiyongError(ValueError):
    """道侣使用指称或规则不允许。"""

    def __init__(self, message: str, *, code: str = "") -> None:
        super().__init__(message)
        self.code = code


class DaolvShiyongConflictError(DaolvShiyongError):
    """道侣使用期间相关状态已经变化。"""


DaolvShiyongKind = Literal["redirect", "medicine", "law"]


@dataclass(frozen=True)
class DaolvShiyongResult:
    """一次道侣使用的结果；具体结果对象由端口返还，本层不解释。"""

    kind: DaolvShiyongKind
    medicine: object | None = None
    law: object | None = None
    commands: tuple[str, ...] = ()


__all__ = [
    "DaolvShiyongConflictError",
    "DaolvShiyongError",
    "DaolvShiyongResult",
]
