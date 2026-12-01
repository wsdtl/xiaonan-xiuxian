"""本地命令驱动器包导出。"""

from __future__ import annotations

from .event import LocalCommandEvent
from .event import local_command_event
from .handler import LocalCommandMatch
from .handler import LocalCommandRule
from .handler import LocalEventHandler
from .manager import LocalDispatchResult
from .manager import LocalReply
from .manager import current_local_event
from .manager import local_manager


async def dispatch(*args, **kwargs) -> LocalDispatchResult:
    """通过本地驱动器分发一条命令。"""

    return await LocalEventHandler.dispatch(*args, **kwargs)


__all__ = (
    "LocalCommandEvent",
    "LocalCommandMatch",
    "LocalCommandRule",
    "LocalDispatchResult",
    "LocalEventHandler",
    "LocalReply",
    "current_local_event",
    "dispatch",
    "local_command_event",
    "local_manager",
)

