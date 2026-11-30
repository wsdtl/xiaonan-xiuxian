"""辅助路由服务：官方 WS 入站 -> 内部身份 / 人工绑定。

NapCat 自动配对已停用；现在只维护 internal_id、QQ 号与 openid 的绑定，
以及群成员关系。所有写操作都由人工绑定后台触发。
"""

from __future__ import annotations

import asyncio
import time

from launch import C, logger
from launch.message_events import (
    MessageEvent,
    subscribe_message_events,
    unsubscribe_message_events,
)

from .backup import start_backup, stop_backup
from .config import EVENT_RETENTION_SECONDS, MAX_EVENTS, AssistRouterSettings
from .contracts import RouteEvent
from .identity import IdentityStore
from .text import normalize_text
from .store import AssistRouterStore

_QUEUE_MAX = 10000


class AssistRouterService:
    def __init__(self, settings: AssistRouterSettings | None = None) -> None:
        self.settings = settings or AssistRouterSettings()
        self.store = AssistRouterStore(
            self.settings.db_path,
            max_events=MAX_EVENTS,
            retention_seconds=EVENT_RETENTION_SECONDS,
        )
        self.identity = IdentityStore(self.settings.db_path)
        self._queue: asyncio.Queue[RouteEvent | None] | None = None
        self._worker: asyncio.Task | None = None
        self._backup_task: asyncio.Task | None = None
        self._started = False

    @property
    def started(self) -> bool:
        return self._started

    def start(self) -> None:
        if self._started:
            return
        self.store.open()
        self.identity.open()
        self._queue = asyncio.Queue(maxsize=_QUEUE_MAX)
        self._worker = asyncio.create_task(
            self._run_worker(), name="assist-router-worker"
        )
        subscribe_message_events(self.on_framework_message)
        self._started = True
        self._start_backup()

    def _start_backup(self) -> None:
        """挂身份库周期备份；测试模式/临时路径由 backup 模块自行跳过。"""

        try:
            self._backup_task = start_backup(self.settings.db_path)
        except Exception:  # noqa: BLE001 - 备份失败不能影响身份服务
            self._backup_task = None
            logger.opt(colors=True).warning(
                C.join(C.warn("辅助路由身份库备份任务未启动"))
            )

    async def stop(self) -> None:
        if not self._started:
            return
        await stop_backup(self._backup_task)
        self._backup_task = None
        unsubscribe_message_events(self.on_framework_message)
        if self._worker is not None and self._queue is not None:
            try:
                self._queue.put_nowait(None)
                await asyncio.wait_for(self._worker, timeout=5)
            except (asyncio.QueueFull, asyncio.TimeoutError):
                self._worker.cancel()
                try:
                    await self._worker
                except asyncio.CancelledError:
                    pass
            self._worker = None
        self._queue = None
        self.store.close()
        self.identity.close()
        self._started = False

    def on_framework_message(self, event: MessageEvent) -> None:
        if event.direction != "incoming" or event.adapter != "qq":
            return
        openid = str(event.platform_user_id or "").strip()
        if not openid:
            return
        try:
            account = self.identity.ensure_account(openid, event.sender_nickname)
            if account is None:
                return
            group_openid = str(event.delivery_target_id or "").strip()
            if group_openid and event.delivery_target_id:
                self.identity.ensure_group(group_openid)
                self.identity.join_group(
                    group_openid, openid, str(account["internal_id"])
                )
        except Exception:  # noqa: BLE001 - 身份失败不能阻断官方消息总线
            logger.opt(colors=True).exception(C.warn("辅助路由身份记录失败"))
        self._enqueue(
            RouteEvent(
                source="qq",
                official_bot_key=event.official_bot_key or "qq",
                scene="group" if event.delivery_target_id else "private",
                delivery_target_id=event.delivery_target_id or event.platform_user_id,
                platform_user_id=event.platform_user_id,
                qq_uin="",
                sender_nickname=event.sender_nickname,
                message_id=event.message_id,
                occurred_at=event.occurred_at,
                text=normalize_text(event.content),
                raw={},
            )
        )

    def _enqueue(self, event: RouteEvent) -> None:
        queue = self._queue
        if queue is None:
            return
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            logger.opt(colors=True).warning(
                C.join(C.warn("辅助路由事件队列已满，丢弃一条事件"))
            )

    async def _run_worker(self) -> None:
        queue = self._queue
        if queue is None:
            return
        while True:
            event = await queue.get()
            try:
                if event is None:
                    return
                await asyncio.to_thread(self._ingest, event)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - 单条事件失败不能杀死工作线程
                logger.opt(colors=True).exception(
                    C.join(C.warn("辅助路由处理事件失败"))
                )
            finally:
                queue.task_done()

    def _ingest(self, event: RouteEvent) -> None:
        if not event.platform_user_id or not event.text:
            return
        self.store.insert_event(event)

    def resolve_internal_id(
        self, *, official_bot_key: str, platform_user_id: str
    ) -> str:
        account = self.identity.ensure_account(platform_user_id, "")
        return str(account["internal_id"]) if account else ""

    def resolve_qq_uin(
        self, *, official_bot_key: str, platform_user_id: str
    ) -> str:
        account = self.identity.account_by_openid(platform_user_id)
        return str(account.get("qq_uin") or "") if account else ""

    def resolve_account_qq(self, *, internal_id: str) -> str:
        return self.identity.account_qq(internal_id)

    def resolve_openid_by_internal_id(self, *, internal_id: str) -> str:
        account = self.identity.account_by_id(internal_id)
        return str(account.get("openid") or "") if account else ""

    def resolve_openid_by_qq(self, *, qq_uin: str) -> str:
        account = self.identity.account_by_qq(qq_uin)
        return str(account.get("openid") or "") if account else ""

    def resolve_qq_group_id(
        self, *, official_bot_key: str, group_openid: str
    ) -> str:
        group = self.identity.group_by_openid(group_openid)
        return str(group.get("qq_group_id") or "") if group else ""

    def display_profile(
        self, *, openid: str, group_openid: str = ""
    ) -> dict[str, object]:
        return self.identity.display_profile(openid, group_openid)

    def resolve_account_internal_id(self, *, identifier: str) -> str:
        """按用户代码、QQ 号或 openid 找到 internal_id；不建号。"""

        value = str(identifier or "").strip()
        if not value:
            return ""
        for lookup in (
            self.identity.account_by_id,
            self.identity.account_by_qq,
            self.identity.account_by_openid,
        ):
            account = lookup(value)
            if account is not None:
                return str(account.get("internal_id") or "")
        return ""

    def bind_qq(self, *, internal_id: str, qq_uin: str) -> dict[str, object]:
        return self.identity.bind_qq(internal_id, qq_uin)

    def bind_qq_by_openid(
        self, *, openid: str, qq_uin: str
    ) -> dict[str, object]:
        return self.identity.bind_qq_by_openid(openid, qq_uin)

    def bind_group(
        self, *, group_id: str, qq_group_id: str
    ) -> dict[str, object]:
        return self.identity.bind_group(group_id, qq_group_id)

    def bind_group_by_openid(
        self, *, group_openid: str, qq_group_id: str
    ) -> dict[str, object]:
        return self.identity.bind_group_by_openid(group_openid, qq_group_id)
