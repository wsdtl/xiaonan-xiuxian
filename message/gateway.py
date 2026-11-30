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


_gateway: MessageGateway | None = None


def bind_gateway(gateway: MessageGateway) -> None:
    global _gateway
    if not isinstance(gateway, MessageGateway):
        raise TypeError("消息网关必须实现 send_message")
    _gateway = gateway


def require_gateway() -> MessageGateway:
    if _gateway is None:
        raise RuntimeError("消息网关尚未注册；请先启动 launch 驱动器")
    return _gateway
