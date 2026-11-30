"""托管玩法微服务的稳定公共契约。"""

from __future__ import annotations

from dataclasses import dataclass

from plugins.xiuxian.game.core.hosting import HostingSession


class HostingFeatureError(RuntimeError):
    def __init__(self, code: str, *, activity_limit: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.activity_limit = activity_limit


@dataclass(frozen=True)
class HostingResult:
    action: str
    session: HostingSession | None
    active: bool = True


__all__ = [
    "HostingFeatureError",
    "HostingResult",
    "HostingSession",
]
