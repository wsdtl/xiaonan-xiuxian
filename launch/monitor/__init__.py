"""平台消息监测：观察、主人身份执行；不自动创建游戏用户。"""

from __future__ import annotations

import asyncio
import inspect
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from launch.message_events import (
    MessageEvent,
    subscribe_message_events,
    unsubscribe_message_events,
)

DEFAULT_LIMIT = 500


@dataclass(frozen=True)
class MonitorRecord:
    """平台侧的一条只读消息快照；不包含游戏角色/存档。"""

    flow_id: int
    direction: str
    adapter: str
    official_bot_key: str
    transport: str
    request_id: str
    internal_id: str
    platform_user_id: str
    delivery_target_id: str
    message_id: str
    occurred_at: float
    message_type: str
    content: str
    sender_nickname: str = ""
    image: object = ""
    interactions: tuple[object, ...] = ()


@dataclass(frozen=True)
class MonitorExecution:
    """主人身份执行结果；不包含自动建号。"""

    ok: bool
    text: str
    actor: str = ""


OwnerProvider = Callable[[], str]
MonitorDispatcher = Callable[[str, str], Awaitable[Any] | Any]


class MessageMonitor:
    """平台消息观察器；只保存最近事件，暂不落库。

    actor_provider 由平台身份层注入：必须是现存主人 internal_id 列表的第一项。
    没有主人或没有 dispatcher 时，执行直接失败，不创建任何账号。
    """

    def __init__(
        self,
        *,
        limit: int = DEFAULT_LIMIT,
        actor_provider: OwnerProvider | None = None,
        dispatcher: MonitorDispatcher | None = None,
    ) -> None:
        if limit < 1:
            raise ValueError("监测缓存至少保留一条")
        self._limit = int(limit)
        self._records: deque[MonitorRecord] = deque(maxlen=self._limit)
        self._subscribers: set[asyncio.Queue[MonitorRecord]] = set()
        self._flow_id = 0
        self._started = False
        self._actor_provider = actor_provider
        self._dispatcher = dispatcher

    @property
    def started(self) -> bool:
        return self._started

    def start(self) -> None:
        if self._started:
            return
        subscribe_message_events(self.handle_event)
        self._started = True

    def stop(self) -> None:
        if not self._started:
            return
        unsubscribe_message_events(self.handle_event)
        self._started = False
        self._subscribers.clear()

    def handle_event(self, event: MessageEvent) -> None:
        """消息总线同步入口；不抛异常给驱动器。"""

        self._flow_id += 1
        record = MonitorRecord(
            flow_id=self._flow_id,
            direction=event.direction,
            adapter=event.adapter,
            official_bot_key=event.official_bot_key,
            transport=event.transport,
            request_id=event.request_id,
            internal_id=event.game_user_id,
            platform_user_id=event.platform_user_id,
            delivery_target_id=event.delivery_target_id,
            message_id=event.message_id,
            occurred_at=event.occurred_at,
            message_type=event.message_type,
            content=event.content,
            sender_nickname=event.sender_nickname,
            image=event.image,
            interactions=tuple(event.interactions),
        )
        self._records.append(record)
        for queue in tuple(self._subscribers):
            try:
                queue.put_nowait(record)
            except asyncio.QueueFull:
                # 监测不能反压真实消息；丢最旧一条再放新记录。
                try:
                    queue.get_nowait()
                    queue.put_nowait(record)
                except asyncio.QueueEmpty:
                    pass

    def recent(self, *, limit: int = 50) -> tuple[MonitorRecord, ...]:
        count = max(1, min(int(limit), self._limit))
        return tuple(self._records)[-count:][::-1]

    def subscribe(self) -> asyncio.Queue[MonitorRecord]:
        queue: asyncio.Queue[MonitorRecord] = asyncio.Queue(maxsize=200)
        self._subscribers.add(queue)
        for record in self.recent(limit=50):
            try:
                queue.put_nowait(record)
            except asyncio.QueueFull:
                break
        return queue

    def unsubscribe(self, queue: asyncio.Queue[MonitorRecord]) -> None:
        self._subscribers.discard(queue)

    def clear(self) -> None:
        self._records.clear()
        self._flow_id = 0

    def actor(self) -> str:
        """当前监测执行身份；只读平台主人配置，不创建账号。"""

        if self._actor_provider is None:
            return ""
        try:
            return str(self._actor_provider() or "").strip()
        except Exception:  # noqa: BLE001 - 监测配置失败不能拖垮服务
            return ""

    async def execute(self, command: str) -> MonitorExecution:
        """用第一个主人身份执行命令；没有主人/驱动器时失败关闭。"""

        actor = self.actor()
        if not actor:
            return MonitorExecution(False, "未配置可用主人，已拒绝执行")
        if self._dispatcher is None:
            return MonitorExecution(False, "平台命令分发器未装配", actor)
        text = str(command or "").strip()
        if not text:
            return MonitorExecution(False, "命令不能为空", actor)
        result = self._dispatcher(actor, text)
        if inspect.isawaitable(result):
            result = await result
        return MonitorExecution(True, str(result or ""), actor)


__all__ = [
    "DEFAULT_LIMIT",
    "MessageMonitor",
    "MonitorExecution",
    "MonitorRecord",
    "OwnerProvider",
    "MonitorDispatcher",
]
