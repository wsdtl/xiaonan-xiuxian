"""道侣使用的稳定请求与结果。"""
from __future__ import annotations

from dataclasses import dataclass


class DaolvShiyongError(ValueError):
    """道侣使用指称或规则不允许。"""


class DaolvShiyongConflictError(DaolvShiyongError):
    """道侣使用期间相关状态已经变化。"""


@dataclass(frozen=True)
class DaolvShiyongAction:
    """重定向回执上的一条动作。"""

    label: str
    command: str


@dataclass(frozen=True)
class DaolvShiyongResult:
    """一次道侣使用的结果；具体结果对象由端口返还，本层不解释。"""

    kind: str
    medicine: object | None = None
    law: object | None = None
    title: str = ""
    message: str = ""
    actions: tuple[DaolvShiyongAction, ...] = ()


__all__ = [
    "DaolvShiyongAction",
    "DaolvShiyongConflictError",
    "DaolvShiyongError",
    "DaolvShiyongResult",
]
