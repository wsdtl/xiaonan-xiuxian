"""QQ 回复管理器。

QQ 驱动器将公共消息对象转换为 OpenAPI 载荷，并按回复目标选择私聊或群聊接口。
"""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any
from weakref import WeakValueDictionary

from launch.log import C, logger
from launch.message_events import emit_message_event, event_from_outgoing
from ..identity import resolve_openid_by_internal_id, resolve_openid_by_qq
from message import coerce_message

from ..context import (
    CONVERSATION_GROUP,
    MENTION_DEFAULT,
    MENTION_NONE,
    MENTION_SENDER,
    SendOptions,
    SendRequest,
    current_message_context,
    current_reply_target,
)
from .client import client
from .event import QqMessageEvent
from .keyboard import validate_keyboard
from .render import render_qq_message
from .target import QqSendTarget

current_qq_event: ContextVar[QqMessageEvent | None] = ContextVar(
    "qq_current_event",
    default=None,
)


@dataclass(frozen=True)
class QqQueuedReply:
    """QQ 待发送回复。

    manager.send 只负责捕获当前事件上下文并入队；真正的 OpenAPI 请求
    由后台 worker 执行，避免业务命令被 QQ 网络耗时拖住。
    """

    message: object
    target: QqSendTarget
    platform_user_id: str
    options: SendOptions
    is_log: bool = True
    request_id: object | None = None
    qq_uin: str = ""
    qq_group_id: str = ""
    internal_id: str = ""


class QqReplyManager:
    """按当前 QQ 事件上下文发送私聊或群聊回复。

    业务层只传入 message；QQ 真正发消息还需要知道本次
    事件是 C2C 还是群事件，以及原始 message_id/event_id。handler
    处理事件前会把 QqMessageEvent 放进 current_event，回复器从这里
    取 QQ 私有上下文，再调用对应 OpenAPI。
    """

    SEND_WORKERS = 8
    MAX_WAITING_REPLIES = 1000
    SHUTDOWN_DRAIN_SECONDS = 3.0

    def __init__(self) -> None:
        self._send_queue: asyncio.Queue[QqQueuedReply] | None = None
        self._send_tasks: set[asyncio.Task] = set()
        self._warmup_task: asyncio.Task | None = None
        self._send_executor: ThreadPoolExecutor | None = None
        self._msg_seq: dict[tuple[str, str], int] = {}
        self._target_locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = (
            WeakValueDictionary()
        )

    async def start(self) -> None:
        """启动 QQ 回复发送队列，并在后台预热 access token。

        回复 worker 是固定数量的常驻协程。业务层调用 manager.send 时只入队，
        不等待 QQ OpenAPI；真正的网络请求由 worker 在后台执行。
        """

        if self._send_tasks:
            return

        self._send_executor = ThreadPoolExecutor(
            max_workers=self.SEND_WORKERS,
            thread_name_prefix="qq-send",
        )
        self._send_queue = asyncio.Queue(maxsize=self.MAX_WAITING_REPLIES)
        for index in range(self.SEND_WORKERS):
            task = asyncio.create_task(
                self._send_worker(index), name=f"qq-send-worker-{index }"
            )
            self._send_tasks.add(task)
            task.add_done_callback(self._send_tasks.discard)

        if client.has_credentials:
            self._warmup_task = asyncio.create_task(
                self._warmup_access_tokens(),
                name="qq-access-token-warmup",
            )

    async def shutdown(self) -> None:
        """停止 QQ 回复发送队列，并释放 HTTP 连接池。

        关闭时先短暂等待队列清空，给已经接收的回复一个发送机会；超过
        SHUTDOWN_DRAIN_SECONDS 仍未发完，就丢弃剩余项，避免停服时一直挂住。
        """

        if self._warmup_task is not None:
            self._warmup_task.cancel()
            await asyncio.gather(self._warmup_task, return_exceptions=True)
            self._warmup_task = None

        queue = self._send_queue
        if queue is not None:
            try:
                await asyncio.wait_for(
                    queue.join(), timeout=self.SHUTDOWN_DRAIN_SECONDS
                )
            except asyncio.TimeoutError:
                dropped = self._drop_waiting_replies(queue)
                logger.opt(colors=True).warning(
                    C.join(
                        C.warn("QQ 回复队列关闭等待超时，丢弃剩余回复"),
                        C.kv("dropped", dropped),
                        C.kv("waiting", queue.qsize()),
                    )
                )

        tasks = list(self._send_tasks)
        for task in tasks:
            task.cancel()

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        self._send_tasks.clear()
        self._send_queue = None
        self._shutdown_executor()
        client.close()

    def _shutdown_executor(self) -> None:
        """关闭 QQ 发送专用线程池，避免 OpenAPI 线程散落到全局线程池。"""

        executor = self._send_executor
        self._send_executor = None
        if executor is None:
            return
        executor.shutdown(wait=True, cancel_futures=True)

    @staticmethod
    def _drop_waiting_replies(queue: asyncio.Queue[QqQueuedReply]) -> int:
        """丢弃还没有被 worker 取走的回复项，保证 queue.join() 不残留。"""

        dropped = 0
        while True:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                return dropped

            queue.task_done()
            dropped += 1

    async def send(
        self,
        message: object,
        is_log: bool = True,
        request_id: object | None = None,
    ) -> bool:
        """发送一条 QQ 回复。

        显式主动发送使用 SendRequest.target，普通调用从当前消息上下文
        推导回复目标和关联用户。
        """

        payload = message.message if isinstance(message, SendRequest) else message
        if coerce_message(payload) is None:
            raise TypeError(
                "QQ 驱动器只接受公共消息对象"
            )
        request = self._normalize_request(message, is_log, request_id)
        target = self._send_target_from_request(request)
        if target is None:
            if request.options.log:
                logger.opt(colors=True).warning(
                    f"{C .warn ('QQ 发送失败，缺少 QQ 发送目标')}"
                )
            return False

        context = current_message_context()
        item = QqQueuedReply(
            message=request.message,
            target=target,
            platform_user_id=self._request_platform_user_id(request, target),
            options=request.options,
            is_log=request.options.log,
            request_id=request.request_id,
            qq_uin=context.qq_uin if context is not None else "",
            qq_group_id=context.qq_group_id if context is not None else "",
            internal_id=context.game_user_id if context is not None else "",
        )

        queue = self._send_queue
        if queue is None:
            if is_log:
                logger.opt(colors=True).warning(
                    C.join(
                        C.warn("QQ 回复队列未启动"),
                        *self._reply_log_parts(item),
                    )
                )
            return False

        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            if is_log:
                logger.opt(colors=True).warning(
                    C.join(
                        C.warn("QQ 回复队列已满"),
                        *self._reply_log_parts(item),
                        C.kv("max_waiting", self.MAX_WAITING_REPLIES),
                    )
                )
            return False

        if is_log:
            logger.opt(colors=True).debug(
                C.join(
                    C.ok("QQ 回复已入队"),
                    *self._reply_log_parts(item),
                )
            )
        return True

    @staticmethod
    def _normalize_request(
        message: object,
        is_log: bool,
        request_id: object | None,
    ) -> SendRequest:
        """把普通 message 和显式 SendRequest 统一成发送请求。"""

        if isinstance(message, SendRequest):
            return message

        return SendRequest(
            message=message,
            target=current_reply_target(),
            options=SendOptions(log=is_log),
            request_id=request_id,
        )

    @staticmethod
    def _send_target_from_request(request: SendRequest) -> QqSendTarget | None:
        """从显式目标或当前事件中取出 QQ 发送目标。"""

        explicit_target = request.target
        if explicit_target is not None and explicit_target.adapter == "qq":
            if request.options.proactive:
                if explicit_target.internal_id:
                    openid = resolve_openid_by_internal_id(
                        explicit_target.internal_id
                    )
                    if not openid:
                        return None
                    if explicit_target.conversation_type == CONVERSATION_GROUP:
                        if not explicit_target.delivery_target_id:
                            return None
                        return QqSendTarget.group(
                            explicit_target.delivery_target_id,
                            platform_user_id=openid,
                        )
                    return QqSendTarget.private(openid)
                # 兼容旧调用方：没有 internal_id 时才使用显式平台目标。
                if explicit_target.conversation_type == CONVERSATION_GROUP:
                    return QqSendTarget.group(
                        explicit_target.delivery_target_id,
                        platform_user_id=explicit_target.platform_user_id,
                    )
                return QqSendTarget.private(explicit_target.platform_user_id)
            driver_target = explicit_target.driver_target
            if isinstance(driver_target, QqSendTarget):
                return driver_target
            if isinstance(driver_target, QqMessageEvent):
                return QqSendTarget.from_event(driver_target)

        event = current_qq_event.get()
        if isinstance(event, QqMessageEvent):
            return QqSendTarget.from_event(event)
        return None

    @staticmethod
    def _request_platform_user_id(request: SendRequest, target: QqSendTarget) -> str:
        """读取本次发送关联的统一游戏用户编号。"""

        reply_target = request.target
        if reply_target is not None and reply_target.platform_user_id:
            return str(reply_target.platform_user_id)
        event = current_qq_event.get()
        if event is not None and event.platform_user_id:
            return event.platform_user_id
        return target.platform_user_id

    async def _send_worker(self, index: int) -> None:
        """后台发送 QQ 回复。

        worker 自己兜住单条发送异常，避免某次 OpenAPI 报错把整个发送协程
        打死。只有 shutdown cancel 时才退出循环。
        """

        queue = self._send_queue
        if queue is None:
            return

        try:
            while True:
                item = await queue.get()
                try:
                    await self._send_direct(item)
                except Exception as exc:  # noqa: BLE001 - 单条发送失败不能终止 worker
                    logger.opt(colors=True, exception=exc).warning(
                        C.join(
                            C.warn("QQ 回复 worker 异常"),
                            C.kv("worker", index),
                        )
                    )
                finally:
                    queue.task_done()
        except asyncio.CancelledError:
            return

    async def _warmup_access_tokens(self) -> None:
        """后台预热唯一 QQ bot 的 access token。"""

        try:
            await self._run_sync(client.get_access_token)
            logger.opt(colors=True).debug(f"{C .ok ('QQ access token 已预热')}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 预热失败不能阻止服务启动
            logger.opt(colors=True, exception=exc).warning(
                f"{C .warn ('QQ access token 预热失败')}"
            )

    async def _send_direct(self, item: QqQueuedReply) -> bool:
        """执行一次 QQ 回复发送；同一会话串行，保证图片/倒计时/结算顺序。"""

        try:
            async with self._target_lock(item.target):
                payload = await self._run_sync(
                    self._send_sync,
                    item.message,
                    item.target,
                    item.options,
                    self._next_msg_seq(item.target),
                )
                if not payload:
                    return False

                emit_message_event(
                    event_from_outgoing(
                        adapter="qq",
                        official_bot_key="qq",
                        transport="qq",
                        game_user_id=item.internal_id or item.qq_uin or item.platform_user_id,
                        platform_user_id=item.platform_user_id,
                        request_id=item.request_id
                        or item.target.event_id
                        or item.target.message_id,
                        delivery_target_id=item.target.group_openid,
                        message_id=item.target.message_id,
                        occurred_at=time.time(),
                        message=item.message,
                    )
                )

                if item.is_log:
                    logger.opt(colors=True).debug(
                        C.join(
                            C.ok("QQ 回复已发送"),
                            *self._reply_log_parts(item),
                            C.kv("msg_type", payload.get("msg_type") or "-"),
                        )
                    )
                return True
        except Exception as exc:  # noqa: BLE001 - QQ 客户端错误统一转换为发送失败
            logger.opt(colors=True, exception=exc).warning(
                C.join(
                    C.warn("QQ 回复发送失败"),
                    *self._reply_log_parts(item),
                )
            )
            return False

    def _target_lock(self, target: QqSendTarget) -> asyncio.Lock:
        """同一 QQ 会话共用一把发送锁，避免多 worker 打乱图片/正文顺序。"""

        destination = target.group_openid if target.is_group else target.platform_user_id
        key = (target.conversation_type, destination)
        # 持锁与等锁的协程保留强引用，发送结束后空闲锁自然释放。
        lock = self._target_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._target_locks[key] = lock
        return lock

    def _next_msg_seq(self, target: QqSendTarget) -> int:
        """同一 msg_id 的被动回复序号；QQ 要求多次回复逐条递增。"""

        message_id = str(target.message_id or "").strip()
        if not message_id:
            return 0
        key = (str(target.group_openid or target.platform_user_id), message_id)
        sequence = self._msg_seq.get(key, 0) + 1
        self._msg_seq[key] = sequence
        if len(self._msg_seq) > 2000:
            self._msg_seq.pop(next(iter(self._msg_seq)))
        return sequence

    async def _run_sync(self, func, *args):
        """在 QQ 发送专用线程池里运行同步 OpenAPI 调用。

        发送链路必须走本驱动器自己的线程池，便于统一关闭和排查线程残留。
        如果这里没有线程池，说明 manager.start() 没有按生命周期执行。
        """

        executor = self._send_executor
        if executor is None:
            raise RuntimeError("QQ 发送线程池未启动")
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(executor, func, *args)

    @staticmethod
    def _send_sync(
        message: object,
        target: QqMessageEvent | QqSendTarget,
        options: SendOptions | None = None,
        msg_seq: int = 0,
    ) -> dict:
        """在线程中执行 QQ OpenAPI 调用，避免阻塞 async 事件循环。"""

        send_target = (
            QqSendTarget.from_event(target)
            if isinstance(target, QqMessageEvent)
            else target
        )
        options = options or SendOptions()
        payload = QqReplyManager._message_payload(message, send_target, options)
        if not payload:
            return {}
        if msg_seq and send_target.message_id:
            payload["msg_seq"] = msg_seq

        if send_target.is_group:
            client.send_group_payload(
                send_target.group_openid,
                payload,
                send_target.message_id,
                send_target.event_id,
            )
        else:
            client.send_c2c_payload(
                send_target.platform_user_id,
                payload,
                send_target.message_id,
                send_target.event_id,
                is_wakeup=send_target.is_wakeup,
            )
        return payload

    @staticmethod
    def _reply_log_parts(item: QqQueuedReply) -> list[str]:
        """生成 QQ 回复日志摘要。"""

        return [
            C.kv("type", "群聊" if item.target.is_group else "私聊"),
            C.kv("user", item.qq_uin or item.platform_user_id or "-"),
            C.kv(
                "target",
                item.qq_group_id or ("群聊" if item.target.is_group else "私聊"),
            ),
            C.kv("request_id", item.request_id or "-"),
        ]

    @staticmethod
    def _message_payload(
        message: object, target: QqSendTarget, options: SendOptions
    ) -> dict:
        """将公共消息投影为 QQ OpenAPI 载荷，再应用称呼选项。"""

        projected = render_qq_message(message)
        payload = QqReplyManager._payload_from_kind(projected, target)
        return QqReplyManager._apply_mention(payload, target, options)

    @staticmethod
    def _payload_from_kind(message: dict, target: QqSendTarget) -> dict:
        """按 QQ 驱动器 kind 协议生成官方 OpenAPI payload。"""

        kind = str(message.get("kind") or "").strip().lower()
        if not kind:
            raise ValueError("QQ 回复协议缺少 kind 字段")

        if kind == "text":
            return QqReplyManager._with_common_fields(
                QqReplyManager._text_payload(message.get("content", "")),
                message,
            )
        if kind == "markdown":
            return QqReplyManager._with_common_fields(
                QqReplyManager._markdown_payload(message), message
            )
        if kind == "image":
            return QqReplyManager._with_common_fields(
                QqReplyManager._image_payload(
                    message.get("image"), target, message.get("content")
                ),
                message,
            )
        if kind == "media":
            return QqReplyManager._with_common_fields(
                QqReplyManager._media_payload(message, target), message
            )
        raise ValueError(f"QQ 回复协议 kind 不支持：{kind }")

    @staticmethod
    def _markdown_payload(message: dict) -> dict:
        """生成 QQ markdown 消息载荷，保留业务层已经生成的按钮。"""

        markdown = (
            dict(message.get("markdown") or {})
            if isinstance(message.get("markdown"), dict)
            else {}
        )
        content = str(message.get("content") or markdown.get("content") or "")
        if content:
            markdown["content"] = content
        keyboard = message.get("keyboard")
        if QqReplyManager._has_keyboard_buttons(keyboard):
            keyboard = validate_keyboard(keyboard)
            if not markdown:
                # 纯按钮消息仍要有 Markdown 载荷。
                markdown["content"] = " "
        else:
            keyboard = None
        if not markdown:
            return {}

        payload: dict[str, Any] = {
            # 这个顶层 content 就是客户端显示的**卡片正文**（写成零宽会把正文整段弄没）。
            # 原先是一个空格临时位：正文实际走 markdown.content，这里只求非空。
            "content": " ",
            "msg_type": 2,
            "markdown": markdown,
        }
        if keyboard is not None:
            payload["keyboard"] = keyboard
        return payload

    @staticmethod
    def _image_payload(
        message: object, target: QqSendTarget, content: object = None
    ) -> dict:
        """生成 QQ 纯图片消息载荷。

        QQ 纯图片回复不能直接把 BytesIO/bytes 塞进发消息接口，需要先上传
        到当前会话的 /files 接口拿 file_info，再用 msg_type=7 发送 media。
        """

        image_bytes = QqReplyManager._read_image_bytes(message)
        if not image_bytes:
            raise ValueError("QQ 图片消息内容为空或格式不支持")

        if target.is_group:
            file_info = client.upload_group_image(target.group_openid, image_bytes)
        else:
            file_info = client.upload_c2c_image(target.platform_user_id, image_bytes)

        return {
            "content": str(content or ""),
            "msg_type": 7,
            "media": {"file_info": file_info},
        }

    @staticmethod
    def _media_payload(message: dict, target: QqSendTarget | None = None) -> dict:
        """生成 QQ 富媒体 payload。

        media 有两种写法：
        - {"file_info": ...}：调用方已经上传，直接发送；
        - {"data": bytes, "kind": "video|audio|file", "name": ...}：由这里按
          当前会话上传到 /files，拿到 file_info 再发送。
        两者同时存在时以 file_info 为准，避免重复上传。
        """

        media = message.get("media")
        if isinstance(media, str):
            media = {"file_info": media}
        if not isinstance(media, dict) or not media:
            return {}

        file_info = str(media.get("file_info") or "").strip()
        if file_info:
            media_obj = dict(media)
        elif media.get("data") is not None:
            media_obj = QqReplyManager._upload_media(media, target)
        else:
            media_obj = dict(media)
        return {
            "content": str(message.get("content") or " "),
            "msg_type": 7,
            "media": media_obj,
        }

    @staticmethod
    def _upload_media(media: dict, target: QqSendTarget | None) -> dict:
        """把 media.data 上传成当前会话的 file_info，返回 media 对象。"""

        if target is None:
            raise ValueError("QQ 媒体消息缺少发送目标，无法上传")
        data = QqReplyManager._read_media_bytes(media.get("data"))
        if not data:
            raise ValueError("QQ 媒体消息内容为空")
        kind = str(media.get("kind") or "").strip().lower()
        if not kind:
            raise ValueError("QQ 媒体消息缺少 kind（video/audio/file）")
        name = str(media.get("name") or "").strip()
        if target.is_group:
            file_info = QqReplyManager._call_media_upload(
                client.upload_group_media,
                target.group_openid,
                data,
                kind,
                name,
            )
        else:
            file_info = QqReplyManager._call_media_upload(
                client.upload_c2c_media,
                target.platform_user_id,
                data,
                kind,
                name,
            )
        return {"file_info": file_info}

    @staticmethod
    def _call_media_upload(
        upload, target_id: str, data: bytes, kind: str, name: str
    ) -> str:
        """调用 client 的媒体上传入口；没有文件名时保持三参数调用。"""

        if name:
            return upload(target_id, data, kind, name=name)
        return upload(target_id, data, kind)

    @staticmethod
    def _with_common_fields(payload: dict, message: dict) -> dict:
        """附加 QQ 官方通用发送字段。"""

        if not payload:
            return payload
        result = dict(payload)
        message_reference = message.get("message_reference")
        if isinstance(message_reference, dict) and message_reference:
            result["message_reference"] = dict(message_reference)
        if message.get("msg_seq") is not None:
            result["msg_seq"] = int(message["msg_seq"])
        return result

    @staticmethod
    def _text_payload(content: str) -> dict:
        """生成 QQ 普通文本消息载荷。"""

        content = str(content).strip()
        if not content:
            return {}
        return {
            "content": content,
            "msg_type": 0,
        }

    @staticmethod
    def _apply_mention(
        payload: dict, target: QqSendTarget, options: SendOptions
    ) -> dict:
        """按发送选项给群消息补 at。"""

        mention_text = QqReplyManager._mention_text(target, options)
        if not payload or not mention_text:
            return payload
        result = dict(payload)
        msg_type = int(result.get("msg_type") or 0)

        if msg_type == 2 and isinstance(result.get("markdown"), dict):
            markdown = dict(result["markdown"])
            markdown["content"] = QqReplyManager._prepend_mention(
                mention_text,
                str(markdown.get("content") or ""),
            )
            result["markdown"] = markdown
            # 顶层 content 保持 `_markdown_payload` 给的那个临时空格（QQ 会吃掉它），
            # **不要**改写成 @ 本身：那会在卡片外多渲染出一行孤零零的 @。
            # @ 已经写在 markdown 正文开头，QQ 按 `<@id>` 认。
            return result

        result["content"] = QqReplyManager._prepend_mention(
            mention_text,
            str(result.get("content") or ""),
        )
        return result

    @staticmethod
    def _mention_text(target: QqSendTarget, options: SendOptions) -> str:
        """计算本次群消息的 at 文本。"""

        if not target.is_group:
            return ""

        value = str(options.mention or MENTION_DEFAULT).strip()
        if not value or value in {MENTION_DEFAULT, MENTION_NONE}:
            return ""
        if value == MENTION_SENDER:
            # 用**平台昵称**做文本 @：QQ 照原样显示，不像 `<@id>` 芯片那样在卡片里多占一行。
            # 拿不到昵称（例如非消息触发的主动推送）才回退芯片。
            context = current_message_context()
            name = str(getattr(context, "sender_nickname", "") or "").strip()
            return f"@{name }" if name else f"<@{target .platform_user_id }>"
        if value.startswith("<@"):
            return value
        if value.startswith("@"):
            return value
        candidate = value.strip().lstrip("!")
        if candidate.isdigit():
            openid = resolve_openid_by_qq(candidate)
            if openid:
                return f"<@{openid}>"
            # 没有可信 openid 时不发 QQ 不认的死芯片，退化为纯文本。
            return f"@{candidate}"
        return f"<@{candidate}>"

    @staticmethod
    def _prepend_mention(mention_text: str, content: str) -> str:
        """把 at 放在正文开头，避免重复添加。"""

        text = str(content or "")
        if not text.strip():
            return mention_text
        if text.lstrip().startswith(mention_text):
            return text
            # 正文以 markdown 控制符开头时（`>` 引用、`#` 标题、`-`/`1.` 列表、`|` 表格、
            # `*` 加粗——人物头就是加粗开头），称呼不能贴上去——一贴，控制符就不在行首了，
            # 整张卡的版式会散（宗门那张卡就是这样）；加粗开头时贴上去也会把 at 和人物头挤在同一行。
            # 这种时候称呼单独占一行；其余情况紧贴（帮助那张卡的正例样子）。
        if text[0].isspace() or text[0] in ">#|-`*" or (text[0].isdigit() and "." in text[:3]):
            return f"{mention_text }\n{text }"
            # 其余情况紧贴（帮助那张卡的正例样子）。
        return f"{mention_text }{text }"

    @staticmethod
    def _read_media_bytes(message: object) -> bytes:
        """读取媒体二进制，支持 bytes、BytesIO、Path 和类文件对象。"""

        return QqReplyManager._read_image_bytes(message)

    @staticmethod
    def _read_image_bytes(message: object) -> bytes:
        """读取图片二进制，支持 bytes、BytesIO 和 Path。"""

        if isinstance(message, bytes):
            return message
        if isinstance(message, bytearray | memoryview):
            return bytes(message)
        if isinstance(message, BytesIO):
            position = message.tell()
            message.seek(0)
            data = message.read()
            message.seek(position)
            return data
        if isinstance(message, Path):
            return message.read_bytes()
        if hasattr(message, "read"):
            return QqReplyManager._read_file_like_bytes(message)
        return b""

    @staticmethod
    def _read_file_like_bytes(message: object) -> bytes:
        """读取类文件对象，尽量恢复原始指针位置。"""

        position = None
        try:
            if hasattr(message, "tell"):
                position = message.tell()
            if hasattr(message, "seek"):
                message.seek(0)
            data = message.read()
        finally:
            if position is not None and hasattr(message, "seek"):
                message.seek(position)

        if isinstance(data, str):
            return data.encode("utf-8")
        if isinstance(data, bytes):
            return data
        if isinstance(data, bytearray | memoryview):
            return bytes(data)
        return b""

    @staticmethod
    def _has_keyboard_buttons(value: object) -> bool:
        """判断 QQ keyboard 中是否真的有按钮，避免发送空键盘。"""

        if not isinstance(value, dict):
            return False
        if value.get("id"):
            return True
        content = value.get("content", {})
        if not isinstance(content, dict):
            return False
        rows = content.get("rows", [])
        if not isinstance(rows, list):
            return False
        return any(isinstance(row, dict) and bool(row.get("buttons")) for row in rows)


qq_manager = QqReplyManager()
