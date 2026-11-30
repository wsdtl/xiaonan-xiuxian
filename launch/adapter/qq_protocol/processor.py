"""QQ 驱动器协议中立的派发运行时。

入站传输只保留官方网关 WebSocket。命令注册表、事件处理函数和事件队列
只在这里维护一份；传输自己的握手、心跳、排队策略仍留在 qq_ws。

共用模块级运行时必须引用计数：`.env` 允许同时启用两个传输，关闭时先关的
那一个不能把另一个还在使用的队列拆掉。
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

from launch.config import config
from launch.log import C, logger

from message import RawText, send

from ..context import (
    CONVERSATION_GROUP,
    CONVERSATION_PRIVATE,
    MENTION_NONE,
    MessageContext,
    ReplyTarget,
)
from ..identity import (
    resolve_identity_profile,
    resolve_internal_id,
    resolve_qq_group_id,
    resolve_qq_uin,
    resolve_route_fields,
)
from ..request_scope import request_scope
from ..shared_dispatch import MessageDispatchMixin
from .event import QqMessageEvent, parse_message_event, rewrite_mentions_to_qq
from .manager import current_qq_event, qq_manager
from .rules import QqCommandMatch, QqCommandRegistry
from .runtime import QqDriverRuntime

# 两个传输共用的命令注册表与事件队列。
registry = QqCommandRegistry()
driver_runtime = QqDriverRuntime()

# 当前正在运行的传输数量；归零时才真正释放共享资源。
_running_transports = 0


def registry_log_parts() -> list[str]:
    """生成命令索引规模的启动日志片段，两个传输共用。"""

    return [
        C.kv("fullmatch", registry.fullmatch_count),
        C.kv("command", registry.command_count),
        C.kv("regex", registry.regex_rule_count),
    ]


async def start_dispatch_runtime(transport: str) -> None:
    """启动共享派发运行时；第二个传输只增加引用计数。"""

    global _running_transports
    _running_transports += 1
    if _running_transports > 1:
        logger.opt(colors=True).debug(
            C.join(
                C.ok("QQ 派发运行时已被其他传输启动"),
                C.kv("transport", transport),
                C.kv("refs", _running_transports),
            )
        )
        return

    registry.build_index()
    await qq_manager.start()
    await driver_runtime.start(
        process_event=process_message_event,
        event_log_parts=event_log_parts,
    )


async def stop_dispatch_runtime(transport: str) -> None:
    """停止共享派发运行时；仅最后一个传输会真正释放资源。"""

    global _running_transports
    if _running_transports <= 0:
        return

    _running_transports -= 1
    if _running_transports > 0:
        logger.opt(colors=True).debug(
            C.join(
                C.ok("QQ 派发运行时仍被其他传输使用"),
                C.kv("transport", transport),
                C.kv("refs", _running_transports),
            )
        )
        return

    await driver_runtime.shutdown()
    await qq_manager.shutdown()


async def submit_event(
    event: QqMessageEvent, *, transport: str, official_bot_key: str
) -> None:
    """把一条已经解析的 QQ 事件送入共享队列。

    传输方式由驱动器显式传入；后台队列负责单用户串行、全局并发上限和 event_id 去重。
    """

    event = replace(
        event,
        content=rewrite_mentions_to_qq(
            event.content,
            event.mention_ids,
            lambda platform_user_id: resolve_qq_uin(
                official_bot_key=official_bot_key,
                platform_user_id=platform_user_id,
            ),
        ),
        transport=transport,
        official_bot_key=official_bot_key,
    )
    await driver_runtime.enqueue_event(
        event, transport=transport, official_bot_key=official_bot_key
    )


def parse_gateway_event(payload: dict, event_type: str = "") -> QqMessageEvent | None:
    """把一条网关 op 0 payload 解析成规整事件。

    官方事件 payload 只在这一处解析；
    这里额外做一次事件类型检查，让不关心的事件在入队前就被挡掉。
    """

    if not event_type:
        event_type, _data = _payload_event(payload)
    if event_type not in _SUPPORTED_EVENT_TYPES:
        return None
    return parse_message_event(payload, bot_name=bot_name())


def _payload_event(payload: dict) -> tuple[str, dict]:
    """从 payload 中读取事件类型与事件体，避免重复导入 ws 协议层。"""

    event_type = str(payload.get("t") or "").strip()
    data = payload.get("d")
    return event_type, data if isinstance(data, dict) else {}


_SUPPORTED_EVENT_TYPES = frozenset(
    {
        "C2C_MESSAGE_CREATE",
        "GROUP_AT_MESSAGE_CREATE",
        "GROUP_MESSAGE_AT_CREATE",
        "GROUP_MESSAGE_CREATE",
        "INTERACTION_CREATE",
    }
)


async def process_message_event(event: QqMessageEvent) -> bool:
    """在 QQ 当前事件上下文中匹配命令并执行回调。

    这是两个入站传输共用的唯一处理入口：命令匹配、block 执行计划、命令守卫
    和业务回调的参数注入都在这里完成，传输层不重复实现。
    """

    event_token = current_qq_event.set(event)
    try:
        # 一条消息 = 一次请求：业务挂在这段范围里的资源（核心库连接复用）随消息收尾。
        with request_scope():
            matched = registry.match(event.content)
            if not matched:
                logger.opt(colors=True).debug(
                    C.join(C.warn("QQ 消息未命中命令"), *event_log_parts(event))
                )
                return False

            route_internal_id = resolve_internal_id(
                official_bot_key=event.official_bot_key,
                platform_user_id=event.platform_user_id,
            )
            if not route_internal_id:
                logger.opt(colors=True).debug(
                    C.join(
                        C.warn("QQ 内部身份尚未建立"),
                        *event_log_parts(event, include_message=False),
                    )
                )
                conversation_type = (
                    CONVERSATION_GROUP if event.is_group else CONVERSATION_PRIVATE
                )
                await send(
                    RawText("身份待确认，请联系管理员"),
                    target=ReplyTarget(
                        adapter="qq",
                        platform_user_id=event.platform_user_id,
                        delivery_target_id=event.group_openid or event.platform_user_id,
                        conversation_type=conversation_type,
                        driver_target=event,
                    ),
                    mention=MENTION_NONE,
                )
                return True

            target = message_context(matched[0], event).plugin
            matched = MessageDispatchMixin._plugin_matches(matched, target)
            if not matched:
                return False

            logger.opt(colors=True).success(
                C.join(
                    C.ok("QQ 命令命中"),
                    *event_log_parts(event),
                    C.kv("cmd", matched_commands_text(matched)),
                    C.kv("handlers", len(matched)),
                )
            )
            execution_plan = MessageDispatchMixin._execution_plan(matched)
            if await MessageDispatchMixin._guards_blocked(
                execution_plan,
                event,
                message_context=message_context,
                manager=qq_manager,
            ):
                return True

            for item in execution_plan:
                await MessageDispatchMixin._call_rule(
                    item,
                    event,
                    message_context=message_context,
                    manager=qq_manager,
                    raw_message=event.content,
                )
            return True
    finally:
        current_qq_event.reset(event_token)


def message_context(item: QqCommandMatch, event: QqMessageEvent) -> MessageContext:
    """构造 QQ 驱动器自己的公共消息上下文。"""

    conversation_type = CONVERSATION_GROUP if event.is_group else CONVERSATION_PRIVATE
    route = resolve_route_fields(
        official_bot_key=event.official_bot_key,
        platform_user_id=event.platform_user_id,
        group_openid=event.group_openid,
    )
    internal_id = route["internal_id"] or resolve_internal_id(
        official_bot_key=event.official_bot_key,
        platform_user_id=event.platform_user_id,
    )
    profile = resolve_identity_profile(
        official_bot_key=event.official_bot_key,
        platform_user_id=event.platform_user_id,
        group_openid=event.group_openid,
    )
    display_code = str(profile.get("display_code") or internal_id).strip()
    bind_user = bool(profile.get("user_bound"))
    bind_group = bool(profile.get("group_bound"))
    bind_user_code = str(profile.get("user_code") or internal_id).strip()
    bind_group_code = str(profile.get("group_code") or "").strip()
    group_id = str(profile.get("group_id") or "").strip()
    reply_target = ReplyTarget(
        adapter="qq",
        platform_user_id=event.platform_user_id,
        delivery_target_id=event.group_openid or event.platform_user_id,
        conversation_type=conversation_type,
        driver_target=event,
        internal_id=internal_id,
    )
    return MessageContext(
        adapter="qq",
        game_user_id=internal_id,
        request_id=event.event_id or event.interaction_id or event.message_id,
        command=item.command,
        message=item.message,
        raw_message=event.content,
        conversation_type=conversation_type,
        reply_target=reply_target,
        sender_nickname=event.sender_nickname,
        qq_uin=route["qq_uin"],
        qq_group_id=route["qq_group_id"],
        display_id=route["qq_uin"] or event.platform_user_id,
        display_code=display_code,
        bind_user=bind_user,
        bind_group=bind_group,
        bind_user_code=bind_user_code,
        bind_group_code=bind_group_code,
        group_id=group_id,
        mention_ids=event.mention_ids,
    )


def event_log_parts(event: QqMessageEvent, include_message: bool = True) -> list[str]:
    """生成统一的事件日志摘要。"""

    display_user = (
        resolve_qq_uin(
            official_bot_key=event.official_bot_key,
            platform_user_id=event.platform_user_id,
        )
        or "未绑定"
    )
    display_group = (
        resolve_qq_group_id(
            official_bot_key=event.official_bot_key,
            group_openid=event.group_openid,
        )
        or "未绑定"
        if event.group_openid
        else "-"
    )
    parts = [
        C.kv("type", event_type_label(event.event_type)),
        C.kv("user", display_user),
        C.kv("group", display_group),
    ]
    if include_message:
        parts.append(C.kv("message", event.content))
    return parts


def event_type_label(event_type: str) -> str:
    """把 QQ 事件类型转成中文短标签。"""

    return {
        "C2C_MESSAGE_CREATE": "私聊",
        "GROUP_AT_MESSAGE_CREATE": "群艾特",
        "GROUP_MESSAGE_AT_CREATE": "群艾特",
        "GROUP_MESSAGE_CREATE": "群聊",
        "INTERACTION_CREATE": "按钮",
    }.get(event_type, event_type or "-")


def matched_commands_text(items: list[QqCommandMatch]) -> str:
    """压缩本次命中的命令片段，避免刷满日志。"""

    commands: list[str] = []
    seen: set[str] = set()
    for item in items:
        command = item.command or "-"
        if command in seen:
            continue
        seen.add(command)
        commands.append(command)
    if not commands:
        return "-"
    text = "、".join(commands[:3])
    if len(commands) > 3:
        text = f"{text } 等{len (commands )}个"
    return text


def bot_name() -> str:
    """读取配置里的机器人展示名。"""

    return config.get("QQ_BOT_NAME", "")


def payload_log_parts(payload: dict) -> list[str]:
    """生成事件 payload 摘要。"""

    data = payload.get("d") if isinstance(payload.get("d"), dict) else {}
    return [
        C.kv("op", payload.get("op") or "-"),
        C.kv("type", payload.get("t") or "-"),
        C.kv("event", payload.get("id") or "-"),
        C.kv("msg", data.get("id") or "-"),
    ]


__all__ = [
    "bot_name",
    "driver_runtime",
    "event_log_parts",
    "event_type_label",
    "matched_commands_text",
    "message_context",
    "payload_log_parts",
    "parse_gateway_event",
    "process_message_event",
    "registry",
    "registry_log_parts",
    "start_dispatch_runtime",
    "stop_dispatch_runtime",
    "submit_event",
]
