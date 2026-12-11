"""平台聊天台、消息监测及 QQ 投递。"""

from __future__ import annotations

import html
from typing import Any, Literal
from uuid import uuid4

from fastapi import Depends, Request
from fastapi.responses import JSONResponse, Response

from launch import OnEvent
from launch.adapter import MENTION_NONE, dispatch_local_message
from launch.adapter.qq_protocol import qq_group_target, qq_private_target
from launch.monitor import DEFAULT_LIMIT, MessageMonitor, MonitorRecord
from message import RawText, send

from .auth import (
    OwnerConfigError, PlatformSession, owner_internal_ids, resolve_account_internal_id,
)
from .deps import require_csrf, require_owner
from .page_contrib import EndpointSpec, PageContribution
from .monitor_presentation import image_type, image_url, markdown_html, safe_url
from .pages import PageSpec
from .shell import JSON_HEADERS



async def _dispatch(actor: str, command: str) -> object:
    """用平台本地驱动器执行命令；actor 必须是已经存在的主人。"""

    return await dispatch_local_message(
        game_user_id=actor,
        raw_message=command,
        sender_nickname="平台监测",
    )


monitor = MessageMonitor()
OnEvent.connect()(monitor.start)
OnEvent.disconnect()(monitor.stop)


def _first_owner() -> str:
    try:
        owners = owner_internal_ids()
    except OwnerConfigError:
        return ""
    return next(
        (owner for owner in owners if resolve_account_internal_id(identifier=owner) == owner),
        "",
    )


def _qq_contacts(records: tuple[MonitorRecord, ...]) -> dict[str, tuple[str, str]]:
    contacts = {}
    for record in records:
        if record.adapter != "qq" or record.direction != "incoming":
            continue
        if not record.platform_user_id:
            continue
        address = record.delivery_target_id or record.platform_user_id
        kind = "群" if record.delivery_target_id else "好友"
        label = address if kind == "群" else record.sender_nickname or address
        contacts.setdefault(f"{kind}:{address}", (kind, label))
    return contacts


def _record_json(record: MonitorRecord) -> dict[str, Any]:
    actions = []
    inline_ids = set()
    if record.adapter == "local" and record.direction == "outgoing":
        for item in record.interactions:
            if item.permission != "everyone":
                continue
            if item.kind == "action" and item.behavior == "link" and (href := safe_url(item.data)):
                actions.append({"label": item.label, "href": href, "behavior": "link", "id": item.action_id})
            elif item.behavior in {"fill", "send", "callback"}:
                actions.append({
                    "label": item.label,
                    "command": item.data,
                    "behavior": "send" if item.behavior == "callback" else item.behavior,
                    "id": item.action_id,
                })
                if item.kind == "command_link":
                    inline_ids.add(item.action_id)
    return {
        "flow_id": record.flow_id,
        "direction": record.direction,
        "adapter": record.adapter,
        "transport": record.transport,
        "request_id": record.request_id,
        "internal_id": record.internal_id,
        "platform_user_id": record.platform_user_id,
        "delivery_target_id": record.delivery_target_id,
        "message_id": record.message_id,
        "occurred_at": record.occurred_at,
        "message_type": record.message_type,
        "content": record.content,
        "content_html": markdown_html(record, frozenset(inline_ids)),
        "image_url": image_url(record),
        "sender_nickname": record.sender_nickname,
        "actions": actions,
    }


def _page(_session: PlatformSession) -> str:
    monitor.start()
    actor = _first_owner()
    return f"""<div class="pc">
<header class="xn-head"><p class="xn-eyebrow">后台 · 平台</p><h1 class="xn-title">平台聊天台</h1></header>
<section class="xn-bar">
<label class="xn-field"><span>消息来源</span><select class="xn-select" id="filter"><option value="">全部</option><option value="qq">QQ</option><option value="local">本地</option></select></label>
<output class="xn-note" id="refresh-status" aria-live="polite">正在读取消息流水</output>
</section>
<ol class="pc-records" id="records" aria-label="消息流水"></ol>
<form class="xn-panel pc-composer" id="composer">
<div class="xn-row">
<label class="xn-field"><span>发送方式</span><select class="xn-select" id="mode"><option value="local">本地 · {html.escape(actor or "未配置主人")}</option><option value="qq">QQ 机器人</option></select></label>
<label class="xn-field" id="contact-field" hidden><span>QQ 会话</span><select class="xn-select" id="contact"></select></label>
</div>
<label class="xn-field is-block"><span class="xn-field-label">消息</span><textarea class="xn-textarea" id="content" rows="2" maxlength="4000" required></textarea></label>
<div class="xn-row"><button class="xn-btn is-primary" type="submit">核对操作</button><output class="xn-note" id="result" aria-live="polite"></output></div>
<section class="xn-callout pc-review" id="review" aria-label="操作确认" hidden>
<p id="review-target"></p><p id="review-content"></p>
<div class="xn-row"><button class="xn-btn" id="review-cancel" type="button">返回编辑</button><button class="xn-btn is-primary" id="review-submit" type="button">确认提交</button></div>
</section>
</form>
</div>"""


def console_page() -> PageContribution:
    return PageContribution(
        PageSpec("console", "平台聊天台", "/admin/console", access="owner", audience="主人",
                 menu_group="后台", surface="admin", parent="admin"),
        _page, "wide", ("console.css",), "console.js",
    )


def console_recent(
    adapter: Literal["", "local", "qq"] = "",
    session: PlatformSession = Depends(require_owner),
) -> JSONResponse:
    monitor.start()
    snapshot = monitor.recent(limit=DEFAULT_LIMIT)
    records = [record for record in snapshot if not adapter or record.adapter == adapter][:50]
    return JSONResponse(
        {
            "records": [_record_json(record) for record in records],
            "contacts": [
                {"id": address, "kind": kind, "label": label}
                for address, (kind, label) in _qq_contacts(snapshot).items()
            ],
        },
        headers=dict(JSON_HEADERS),
    )


def console_media(flow_id: int, _: PlatformSession = Depends(require_owner)) -> Response:
    headers = dict(JSON_HEADERS)
    record = next((item for item in monitor.recent(limit=DEFAULT_LIMIT) if item.flow_id == flow_id), None)
    if record is not None and (media_type := image_type(record.image)):
        return Response(record.image, media_type=media_type, headers=headers)
    return JSONResponse({"detail": "消息图片已过期或不可用"}, status_code=404, headers=headers)


async def console_execute(
    request: Request,
    session: PlatformSession = Depends(require_csrf),
) -> JSONResponse:
    monitor.start()
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 - 非法 JSON 按空命令处理
        payload = {}
    command = payload.get("command") if isinstance(payload, dict) else None
    if not isinstance(command, str) or not command.strip() or len(command) > 4000:
        return JSONResponse(
            {"detail": "命令须为 1 至 4000 字的文本"},
            status_code=400,
            headers=dict(JSON_HEADERS),
        )
    actor = _first_owner()
    if not actor:
        return JSONResponse({"detail": "没有可用的主人身份"}, status_code=409,
                            headers=dict(JSON_HEADERS))
    result = await _dispatch(actor, command.strip())
    return JSONResponse(
        {
            "ok": True, "matched": result.matched, "actor": actor,
            "matched_count": result.matched_count, "event_id": result.event.event_id,
        },
        headers=dict(JSON_HEADERS),
    )


async def console_send(
    payload: dict[str, Any],
    session: PlatformSession = Depends(require_csrf),
) -> JSONResponse:
    address = payload.get("target")
    content = payload.get("content")
    contacts = _qq_contacts(monitor.recent(limit=DEFAULT_LIMIT))
    headers = dict(JSON_HEADERS)
    if not isinstance(address, str) or address not in contacts:
        return JSONResponse({"detail": "QQ 会话不可用"}, status_code=400, headers=headers)
    if not isinstance(content, str) or not content.strip() or len(content) > 4000:
        return JSONResponse({"detail": "消息须为 1 至 4000 字的文本"}, status_code=400, headers=headers)
    kind, _, openid = address.partition(":")
    target = qq_group_target(openid) if kind == "群" else qq_private_target(openid)
    request_id = f"web-qq:{session.internal_id}:{uuid4().hex}"
    queued = await send(RawText(content.strip()), target=target, mention=MENTION_NONE,
                        request_id=request_id, proactive=True)
    if not queued:
        return JSONResponse({"detail": "QQ 发送队列不可用"}, status_code=503, headers=headers)
    return JSONResponse({"queued": True, "request_id": request_id}, status_code=202, headers=headers)


def console_endpoints() -> tuple[EndpointSpec, ...]:
    base = "/admin/console"
    return (
        EndpointSpec("console-recent", "GET", f"{base}/api/recent", "owner_read", console_recent),
        EndpointSpec("console-media", "GET", f"{base}/media/{{flow_id}}", "owner_read", console_media),
        EndpointSpec("console-execute", "POST", f"{base}/execute", "owner_write", console_execute),
        EndpointSpec("console-send", "POST", f"{base}/send", "owner_write", console_send),
    )


__all__ = ["monitor", "console_page", "console_endpoints"]
