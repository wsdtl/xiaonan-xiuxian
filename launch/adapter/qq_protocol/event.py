"""QQ webhook 事件解析。

QQ 原始 payload 保留在 raw 中，但驱动器内部只把命令系统需要的字段
提取成 QqMessageEvent，避免业务派发层反复处理开放平台的原始结构。
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

FIRST_LEADING_MENTION_RE = re.compile(r"^\s*<@([^>]+)>")
FIRST_LEADING_DISPLAY_MENTION_RE = re.compile(r"^\s*@([^\s]+)")
MENTION_RE = re.compile(r"<@([^>]+)>")
GROUP_MESSAGE_EVENT_TYPES = {
    "GROUP_AT_MESSAGE_CREATE",
    "GROUP_MESSAGE_AT_CREATE",
    "GROUP_MESSAGE_CREATE",
}


@dataclass(frozen=True)
class QqMessageEvent:
    """QQ 驱动器内部使用的规整消息事件。

    payload 的原始字段在不同事件类型里并不完全一致。这里把命令系统
    必须关心的字段收敛成固定结构：平台用户 platform_user_id、群聊 group_openid、正文
    content，以及原始 raw payload。QQ 原始 OpenID 字段只在解析时出现。
    """

    event_type: str
    event_id: str
    message_id: str
    content: str
    platform_user_id: str
    group_openid: str
    occurred_at: float
    raw: dict[str, Any]
    interaction_id: str = ""
    sender_nickname: str = ""
    official_bot_key: str = ""
    transport: str = ""
    mention_ids: tuple[str, ...] = ()

    @property
    def is_group(self) -> bool:
        """当前事件是否来自群聊。"""

        return bool(self.group_openid)


def _occurred_at(data: dict) -> float:
    """读取 QQ 事件时间；没有可解析时间时退回接收时间。"""

    raw = data.get("timestamp")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return time.time()
    return value if value > 0 else time.time()


def parse_message_event(payload: dict, *, bot_name: str = "") -> QqMessageEvent | None:
    """从 QQ webhook payload 中提取可处理的消息事件。

    不属于消息创建的事件返回 None，调用方仍会 ACK；字段不完整的消息
    也返回 None，避免后续回复阶段缺少 user_id 或 message_id。

    这里故意不抛异常。QQ webhook 的原则是“能 ACK 就先 ACK”，异常 payload
    不应该拖垮整个回调入口。
    """

    data = payload.get("d")
    if not isinstance(data, dict):
        return None

    event_type = str(payload.get("t") or "").strip()
    if event_type == "INTERACTION_CREATE":
        return parse_interaction_event(payload, data)

    if event_type not in {"C2C_MESSAGE_CREATE", *GROUP_MESSAGE_EVENT_TYPES}:
        return None

    content = normalize_content(
        data.get("content"),
        event_type=event_type,
        mentions=data.get("mentions"),
        bot_name=bot_name,
    )
    message_id = str(data.get("id") or "").strip()
    event_id = str(payload.get("id") or "").strip()
    author = data.get("author") if isinstance(data.get("author"), dict) else {}
    group_openid = str(data.get("group_openid") or data.get("group_id") or "").strip()
    platform_user_id = _message_platform_user_id(author)

    if event_type in GROUP_MESSAGE_EVENT_TYPES and not group_openid:
        return None
    if not content or not message_id or not platform_user_id:
        return None

    return QqMessageEvent(
        event_type=event_type,
        event_id=event_id,
        message_id=message_id,
        content=content,
        platform_user_id=platform_user_id,
        group_openid=group_openid,
        occurred_at=_occurred_at(data),
        raw=payload,
        sender_nickname=extract_sender_nickname(data),
        mention_ids=_mention_ids(data.get("mentions")),
    )


def parse_interaction_event(payload: dict, data: dict) -> QqMessageEvent | None:
    """从 QQ 按钮回调事件中提取可派发的命令事件。

    按钮 action.data 会落到 button_data，驱动器把它当成普通命令正文继续
    派发。interaction_id 额外保留，用于 ACK 点击，避免 QQ 客户端等待失败。
    """

    resolved = _interaction_resolved_data(data)
    content = normalize_content(resolved.get("button_data"))
    interaction_id = str(data.get("id") or payload.get("id") or "").strip()
    event_id = str(payload.get("id") or interaction_id).strip()
    message_id = str(resolved.get("message_id") or "").strip()
    group_openid = str(data.get("group_openid") or data.get("group_id") or "").strip()
    platform_user_id = _interaction_platform_user_id(data, resolved)

    if data.get("group_member_openid") and not group_openid:
        return None
    if not content or not interaction_id or not platform_user_id:
        return None

    return QqMessageEvent(
        event_type="INTERACTION_CREATE",
        event_id=event_id,
        message_id=message_id,
        content=content,
        platform_user_id=platform_user_id,
        group_openid=group_openid,
        occurred_at=_occurred_at(data),
        raw=payload,
        interaction_id=interaction_id,
        sender_nickname=extract_sender_nickname(data),
        mention_ids=_mention_ids(resolved.get("mentions") or data.get("mentions")),
    )


def extract_sender_nickname(data: dict) -> str:
    """尽力读取 QQ 事件携带的发送者名称；user_id 不能冒充名称。"""

    author = data.get("author") if isinstance(data.get("author"), dict) else {}
    member = data.get("member") if isinstance(data.get("member"), dict) else {}
    member_user = member.get("user") if isinstance(member.get("user"), dict) else {}
    for value in (
        author.get("username"),
        author.get("nickname"),
        author.get("nick"),
        member.get("nick"),
        member.get("nickname"),
        member_user.get("username"),
        data.get("sender_name"),
    ):
        name = " ".join(str(value or "").split())
        if name:
            return name
    return ""


def _message_platform_user_id(author: dict) -> str:
    """把 QQ 消息 author 的多种协议字段归一为 user_id。"""

    return _first_id(author, ("user_openid", "member_openid", "id"))


def _interaction_platform_user_id(data: dict, resolved: dict) -> str:
    """把 QQ 按钮回调的多种协议字段归一为 user_id。"""

    return (
        _first_id(data, ("user_openid", "group_member_openid"))
        or str(resolved.get("user_id") or "").strip()
    )


def _first_id(values: dict, keys: tuple[str, ...]) -> str:
    """按协议优先级读取第一个非空编号。"""

    for key in keys:
        value = str(values.get(key) or "").strip()
        if value:
            return value
    return ""


def normalize_content(
    value: Any,
    *,
    event_type: str = "",
    mentions: Any = None,
    bot_name: str = "",
) -> str:
    """清理 QQ 消息正文，并把 QQ at 段转成业务层可识别的入口 ID。

    群聊里用户通常用“@机器人 命令”触发；开头的机器人 at 只表示触发，
    不应该作为业务参数。正文中其它用户 at 先替换成入口 ID；驱动器拿到
    official_bot_key 后，再由 submit_event 统一转成 QQ 号，供业务直接使用。
    """

    text = "" if value is None else str(value)
    if _should_strip_leading_mentions(text, event_type, mentions, bot_name):
        text = _strip_first_leading_mention(text)
    text = _replace_mentions_with_ids(text, mentions)
    return re.sub(r"\s+", " ", text).strip()


def _interaction_resolved_data(data: dict) -> dict:
    """兼容 QQ 文档里的 resolved/resoloved 两种字段写法。"""

    interaction_data = data.get("data")
    if not isinstance(interaction_data, dict):
        return {}
    resolved = interaction_data.get("resolved")
    if isinstance(resolved, dict):
        return resolved
    resoloved = interaction_data.get("resoloved")
    if isinstance(resoloved, dict):
        return resoloved
    if "button_data" in interaction_data:
        return interaction_data
    return {}


def _should_strip_leading_mentions(
    text: str, event_type: str, mentions: Any, bot_name: str
) -> bool:
    """判断开头 at 是否确实是在叫当前机器人。"""

    first = FIRST_LEADING_MENTION_RE.search(text)
    token = ""
    if first:
        token = first.group(1).strip().lstrip("!")
    else:
        first = FIRST_LEADING_DISPLAY_MENTION_RE.search(text)
        if first:
            token = first.group(1).strip()
    if not first:
        return False

    if token == str(bot_name or "").strip().lstrip("@"):
        return True

    you_ids = _you_mention_ids(mentions)
    if token in you_ids:
        return True

    item = _mention_item(mentions, token)
    if item is not None:
        return _is_you_mention(item.get("is_you"))

        # 少数 QQ at 机器人事件可能没有 mentions 详情；这种事件本身就代表
        # “用户在叫机器人”，保留兼容处理。
    return event_type in {"GROUP_AT_MESSAGE_CREATE", "GROUP_MESSAGE_AT_CREATE"}


def _strip_first_leading_mention(text: str) -> str:
    """只移除触发机器人的第一个开头 at，保留后续用户 at 作为业务参数。"""

    if FIRST_LEADING_MENTION_RE.match(text):
        return FIRST_LEADING_MENTION_RE.sub("", text, count=1)
    return FIRST_LEADING_DISPLAY_MENTION_RE.sub("", text, count=1)


def _you_mention_ids(mentions: Any) -> set[str]:
    """从 QQ mentions 列表里提取当前机器人的 mention ID。"""

    if not isinstance(mentions, list):
        return set()

    result: set[str] = set()
    for item in mentions:
        if not isinstance(item, dict):
            continue
        if not _is_you_mention(item.get("is_you")):
            continue
        for key in ("id", "member_openid", "user_openid"):
            value = str(item.get(key) or "").strip().lstrip("!")
            if value:
                result.add(value)
    return result


def _mention_item(mentions: Any, token: str) -> dict | None:
    """按正文里的 mention token 找到 mentions 明细。"""

    if not isinstance(mentions, list):
        return None
    normalized = str(token or "").strip().lstrip("!")
    if not normalized:
        return None
    for item in mentions:
        if not isinstance(item, dict):
            continue
        for key in (
            "id",
            "member_openid",
            "user_openid",
            "username",
            "nickname",
            "nick",
        ):
            value = str(item.get(key) or "").strip().lstrip("!")
            if value and value == normalized:
                return item
    return None


def _replace_mentions_with_ids(text: str, mentions: Any) -> str:
    """把正文里的 <@...> 替换成前后带空格的入口 ID。

    业务层约定：需要指定用户的命令接收普通文本参数。平台 at 先在这里
    转成原始入口 ID；等 submit_event 拿到 official_bot_key 后，再通过身份端口
    转成 QQ 号。解析不到 QQ 号时保留入口 ID，不丢参数。
    机器人自己的 at 只表示“叫机器人处理这条消息”，不属于业务参数。
    """

    mention_ids = _mention_id_map(mentions)
    you_ids = _you_mention_ids(mentions)

    def replace(match: re.Match) -> str:
        token = match.group(1).strip().lstrip("!")
        if token in you_ids:
            return " "
        value = mention_ids.get(token) or token
        return f" {value } " if value else " "

    return MENTION_RE.sub(replace, text)


def _mention_id_map(mentions: Any) -> dict[str, str]:
    """建立 QQ mention 占位 ID 到入口 ID 的映射。

    QQ payload 里正文 `<@...>` 使用的 ID 和 mentions 详情字段可能不完全
    同名。协议字段只在这里归一，后续一律使用 user_id。
    """

    if not isinstance(mentions, list):
        return {}

    result: dict[str, str] = {}
    for item in mentions:
        if not isinstance(item, dict):
            continue

        preferred = _preferred_mention_id(item)
        if not preferred:
            continue

        for key in ("id", "user_openid", "member_openid"):
            token = str(item.get(key) or "").strip().lstrip("!")
            if token:
                result[token] = preferred
    return result


def _preferred_mention_id(item: dict) -> str:
    """读取 mention 对应的 user_id，顺序和事件解析保持一致。"""

    for key in ("user_openid", "member_openid", "id"):
        value = str(item.get(key) or "").strip().lstrip("!")
        if value:
            return value
    return ""


def _mention_ids(mentions: Any) -> tuple[str, ...]:
    """提取正文里可能出现的入口 ID，供后续统一转 QQ 号。"""

    if not isinstance(mentions, list):
        return ()
    result: list[str] = []
    for item in mentions:
        if not isinstance(item, dict):
            continue
        value = _preferred_mention_id(item)
        if value and value not in result:
            result.append(value)
    return tuple(result)


def rewrite_mentions_to_qq(
    content: str,
    mention_ids: tuple[str, ...],
    resolve: Callable[[str], str],
) -> str:
    """把正文中的入口 ID 替换成统一 QQ 号；解析不到时保留原 ID。"""

    text = str(content or "")
    for mention_id in mention_ids:
        value = str(resolve(mention_id) or "").strip()
        if not value or value == mention_id:
            continue
        text = re.sub(
            rf"(?<![0-9A-Za-z]){re .escape (mention_id )}(?![0-9A-Za-z])",
            value,
            text,
        )
    return text


def _is_you_mention(value: Any) -> bool:
    """兼容 bool 和字符串形式的 is_you。"""

    if value is True:
        return True
    return str(value).strip().lower() in {"1", "true", "yes"}
