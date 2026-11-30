"""公共消息协议到 QQ 原生发送协议的翻译：raw / 模板 / 渲染结果。"""

from __future__ import annotations

from message import (
    RawImage,
    RawMedia,
    RawText,
    RenderedMessage,
    RenderedTemplate,
    SendAction,
)

from . import payload
from .payload import QqReplyPayload
from .keyboard import validate_keyboard

MAX_BUTTONS = 25
MAX_BUTTONS_PER_ROW = 3


def render_qq_message(value: object) -> QqReplyPayload:
    """将公共消息对象转换为 QQ 驱动器的内部载荷。"""

    if isinstance(value, RenderedTemplate):
        keyboard = _keyboard(value.actions) if value.actions else None
        return payload.markdown(value.markdown, keyboard=keyboard)
    if isinstance(value, RawText):
        return payload.text(value.content)
    if isinstance(value, RawImage):
        return payload.image(value.image, content=value.caption)
    if isinstance(value, RawMedia):
        return payload.media(
            {"data": value.source, "kind": value.kind, "name": value.name},
            content=value.caption,
        )
    if isinstance(value, RenderedMessage):
        if value.kind == "image":
            return payload.image(value.image, content=value.content)
        if value.kind == "markdown":
            keyboard = _keyboard(value.actions) if value.actions else None
            return payload.markdown(value.content, keyboard=keyboard)
        return payload.text(value.content)
    raise TypeError("QQ 驱动器只接受公共消息对象")


def _keyboard(actions: tuple[SendAction, ...]) -> dict:
    if len(actions) > MAX_BUTTONS:
        raise ValueError(f"QQ keyboard 最多支持 {MAX_BUTTONS } 个按钮")
    buttons = [_button(action) for action in actions]
    rows = [
        {"buttons": buttons[start : start + MAX_BUTTONS_PER_ROW]}
        for start in range(0, len(buttons), MAX_BUTTONS_PER_ROW)
    ]
    return validate_keyboard({"content": {"rows": rows}})


def _button(action: SendAction) -> dict:
    action_type = {
        "link": 0,
        "callback": 1,
        "send": 2,
        "fill": 2,
    }[action.behavior]
    permission_type = {
        "specified": 0,
        "admins": 1,
        "everyone": 2,
    }[action.permission]
    permission: dict = {"type": permission_type}
    if action.permission == "specified":
        permission["specify_user_ids"] = list(action.specified_user_ids)

    native_action: dict = {
        "type": action_type,
        "data": action.data,
        "permission": permission,
        "unsupport_tips": "当前客户端不支持该操作.",
    }
    if action_type == 2:
        native_action["enter"] = action.behavior == "send"
        native_action["reply"] = action.reply

    return {
        "id": action.action_id,
        "render_data": {
            "label": action.label,
            "visited_label": action.visited_label or action.label,
            "style": 1 if action.style == "primary" else 0,
        },
        "action": native_action,
    }
