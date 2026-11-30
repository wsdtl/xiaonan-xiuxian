"""辅助路由的稳定事件与配对结果。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteEvent:
    """一条已归一化的官方 WS 入站事件。"""

    source: str
    official_bot_key: str
    scene: str
    delivery_target_id: str
    platform_user_id: str
    qq_uin: str
    sender_nickname: str
    message_id: str
    occurred_at: float
    text: str
    raw: dict
