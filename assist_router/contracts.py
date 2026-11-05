"""辅助路由的稳定事件与配对结果。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteEvent:
    """一条已归一化的入站消息；两个来源只差 source。"""

    source: str  # qq（官方）/ napcat
    official_bot_key: str
    scene: str  # private / group
    delivery_target_id: (
        str  # qq: group_openid 或 platform_user_id；napcat: qq_group_id 或 qq_uin
    )
    platform_user_id: str  # qq 来源的 openid；napcat 为空
    qq_uin: str  # napcat 来源的 QQ 号；qq 来源为空
    sender_nickname: str
    message_id: str
    occurred_at: float
    text: str
    raw: dict


@dataclass(frozen=True)
class MatchResult:
    """一次配对的候选结果。"""

    qq_event: RouteEvent
    napcat_event: RouteEvent
    score: int
    reason: str
    identity_key: str
