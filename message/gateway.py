"""系统级发送网关注册口。

message/ 不 import launch；驱动器启动时把实际网关注册进来。
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class MessageGateway(Protocol):
    async def send_message(
        self,
        message: object,
        *,
        target: Any = None,
        mention: str | None = None,
        is_log: bool = True,
        request_id: object | None = None,
        proactive: bool = False,
    ) -> bool: ...


#: 已注册的网关；用字典承载，读写都不必写 global。
#: 测试可直接 `setattr(gateway, "_GATEWAY", {"current": 假网关})` 替换。
_GATEWAY: dict[str, MessageGateway | None] = {"current": None}


def bind_gateway(gateway: MessageGateway) -> None:
    """驱动器启动时注册实际网关。"""

    if not isinstance(gateway, MessageGateway):
        raise TypeError("消息网关必须实现 send_message")
    _GATEWAY["current"] = gateway


def require_gateway() -> MessageGateway:
    """取已注册的网关；未注册直接报错，避免静默丢消息。"""

    current = _GATEWAY["current"]
    if current is None:
        raise RuntimeError("消息网关尚未注册；请先启动 launch 驱动器")
    return current
