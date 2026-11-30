from __future__ import annotations

from dataclasses import dataclass


class DuihuanError(ValueError):
    def __init__(self, message: str, *, code: str = "") -> None:
        super().__init__(message)
        self.code = code


class DuihuanConflictError(RuntimeError):
    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DuihuanGrant:
    kind: str
    name: str
    quantity: int


@dataclass(frozen=True)
class DuihuanResult:
    code: str
    code_id: str
    name: str
    granted: str
    replayed: bool
    grants: tuple[DuihuanGrant, ...] = ()




__all__ = ['DuihuanConflictError', 'DuihuanError', 'DuihuanResult']
