from __future__ import annotations

from dataclasses import dataclass


class YixingError(ValueError):
    def __init__(self, detail: str = "", *, reason: str = "", medicine_name: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.medicine_name = medicine_name


class YixingConflictError(RuntimeError):
    pass


@dataclass(frozen=True)
class YixingResult:
    name: str
    gender_before: str
    gender_after: str
    medicine_name: str
    replayed: bool


__all__ = ["YixingConflictError", "YixingError", "YixingResult"]
