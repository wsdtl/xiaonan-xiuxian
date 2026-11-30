from __future__ import annotations

from dataclasses import dataclass


class XigenError(ValueError):
    def __init__(self, detail: str = "", *, reason: str = "", medicine_name: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.medicine_name = medicine_name


class XigenConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class XigenResult:
    name: str
    before: tuple[tuple[str, float], ...] | str
    after: tuple[tuple[str, float], ...] | str
    medicine_name: str
    repeated: int
    replayed: bool


__all__ = ['XigenConflictError', 'XigenError', 'XigenResult']
