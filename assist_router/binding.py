"""主人绑定命令：bq / br 的解析、主人校验与身份端口调用。

只有 OWNER_INTERNAL_ID 能执行；只在群聊执行。点击消息头按钮时没有群号/
QQ 号参数，这里只返回可复制的待补命令，不写身份库。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Literal

from launch.adapter.context import CONVERSATION_GROUP
from launch.adapter.identity import (
    bind_group,
    bind_qq,
    resolve_account_internal_id,
    resolve_account_qq,
)
from launch.config import config

#: QQ 号/群号只接受 5-12 位数字，避免把昵称或命令误当号码。
QQ_PATTERN = re.compile(r"^\d{5,12}$")
#: br@目标 或 br@目标 QQ号；目标由按钮给 internal_id，真实 @ 由驱动器换成 openid/QQ。
BR_AT_PATTERN = re.compile(r"^br@(?P<target>\S+)(?:\s+(?P<qq>\S+))?$")

BindKind = Literal["bq", "br"]
BindReason = Literal[
    "仅主人", "仅群聊", "群号格式错误", "群身份未建立", "缺少目标",
    "目标用户不存在", "QQ号格式错误", "目标已有绑定", "提及不一致",
    "服务不可用", "目标账号不存在", "当前群不存在", "绑定失败",
    "待补群号", "待补QQ号", "群号已绑定", "QQ号已绑定", "群号冲突", "QQ号冲突",
]


@dataclass(frozen=True)
class BindCommand:
    """一条解析后的绑定命令；qq 为空表示还差号码。"""

    kind: BindKind
    target: str = ""
    qq: str = ""

    @property
    def pending(self) -> bool:
        return not self.qq


@dataclass(frozen=True)
class BindResult:
    """绑定结果及回执所需的身份事实。"""

    ok: bool
    reason: BindReason
    target: str = ""
    number: str = ""


OWNER_INTERNAL_PATTERN = re.compile(r"^[23456789abcdefghjkmnpqrstuvwxyz]{4}$")


def _owner_entries() -> tuple[str, ...]:
    """读取主人列表；只接受 JSON 数组，不做旧单值兼容。

    `OWNER_INTERNAL_ID=[]` 表示空列表；写错类型或语法直接报配置错误。
    """

    raw = config.get("OWNER_INTERNAL_ID", "").strip()
    if not raw:
        return ()
    try:
        value = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            'OWNER_INTERNAL_ID 必须是 JSON 数组, 例如 ["222e", "3456967675"]'
        ) from exc
    if not isinstance(value, list):
        raise TypeError(
            'OWNER_INTERNAL_ID 必须是 JSON 数组, 例如 ["222e", "3456967675"]'
        )
    items = [str(item) for item in value]
    result: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item or "").strip().strip("'\"")
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return tuple(result)


def owner_internal_ids() -> tuple[str, ...]:
    """主人列表的规范形态：QQ 项解析成 internal_id，内部 ID 原样保留。

    列表内全部平等，不设首位特权；顺序只用于稳定展示。
    """

    result: list[str] = []
    seen: set[str] = set()
    for entry in _owner_entries():
        internal_id = entry
        if QQ_PATTERN.fullmatch(entry):
            internal_id = resolve_account_internal_id(identifier=entry)
            if not internal_id or resolve_account_qq(internal_id=internal_id) != entry:
                continue
        if not OWNER_INTERNAL_PATTERN.fullmatch(internal_id):
            continue
        if internal_id in seen:
            continue
        seen.add(internal_id)
        result.append(internal_id)
    return tuple(result)


def is_owner(internal_id: object) -> bool:
    """列表内任意一个主人（QQ 或内部 ID 配置）都可执行绑定命令。"""

    value = str(internal_id or "").strip()
    if not OWNER_INTERNAL_PATTERN.fullmatch(value):
        return False
    entries = _owner_entries()
    if value in entries:
        return True
    if not any(QQ_PATTERN.fullmatch(entry) for entry in entries):
        return False
    qq = resolve_account_qq(internal_id=value)
    return bool(QQ_PATTERN.fullmatch(qq)) and qq in entries


def parse_group_command(message: object) -> BindCommand:
    """bq [群号]；无参数时是点击回调，返回待补文本。"""

    return BindCommand("bq", qq=" ".join(str(message or "").split()))


def parse_user_command(
    raw_message: object, message: object = "", mention_ids: object = ()
) -> BindCommand:
    """br@目标 [QQ号] 或 br 目标 [QQ号]；无 QQ 号时返回待补文本。

    带真实 @ 时优先用 mention_ids 锁定目标：机器人 @ 不在账号表里，会被
    过滤掉；剩下的一个 @ 目标就是绑定对象。没有 @ 时按正文/按钮目标解析。
    """

    text = str(raw_message or "").strip()
    matched = BR_AT_PATTERN.fullmatch(text)
    explicit_target = matched.group("target") if matched is not None else ""
    qq = (matched.group("qq") or "") if matched is not None else ""
    payload = str(message or "").strip()
    if not payload and text.casefold().startswith("br"):
        # 允许直接解析完整正文（br 目标 [QQ号]），方便独立测试与命令复用。
        payload = text[2:].strip()
    parts = payload.split()
    if not explicit_target and parts:
        explicit_target = parts[0].lstrip("@")
        if len(parts) > 1:
            qq = qq or parts[1]

    mentions = tuple(
        str(item).strip() for item in (mention_ids or ()) if str(item).strip()
    )
    if not mentions:
        if not explicit_target:
            return BindCommand("br")
        return BindCommand("br", target=explicit_target, qq=qq)

    resolved: list[tuple[str, str]] = []
    for mention in mentions:
        internal_id = resolve_account_internal_id(identifier=mention)
        if internal_id:
            resolved.append((mention, internal_id))
    chosen = ""
    if explicit_target:
        explicit_internal = resolve_account_internal_id(identifier=explicit_target)
        for mention, internal_id in resolved:
            if explicit_target == mention or (
                explicit_internal and explicit_internal == internal_id
            ):
                chosen = mention
                break
    if not chosen and explicit_target and not resolved:
        # 只 @ 了机器人等不可解析 mention：按钮复制的 br@目标 仍然有效。
        chosen = explicit_target
    if not chosen and len(resolved) == 1:
        chosen = resolved[0][0]
    # 只说“br 123456”且只 @ 了一个目标时，单独的数字就是 QQ 号。
    if (
        not qq
        and len(parts) == 1
        and parts[0] != chosen
        and QQ_PATTERN.fullmatch(parts[0])
    ):
        qq = parts[0]
    return BindCommand("br", target=chosen, qq=qq)


async def execute(
    command: BindCommand, *, game_user_id: object, message_context: object
) -> BindResult:
    """校验主人/群聊后执行；缺号码时只回待补命令，零绑定写入。"""

    if not is_owner(game_user_id):
        return BindResult(False, "仅主人")
    if getattr(message_context, "conversation_type", "") != CONVERSATION_GROUP:
        return BindResult(False, "仅群聊")
    if command.kind == "bq":
        return _execute_group(command, message_context)
    return _execute_user(command, message_context)


def _execute_group(command: BindCommand, message_context: object) -> BindResult:
    if command.pending:
        return BindResult(True, "待补群号")
    if not QQ_PATTERN.fullmatch(command.qq):
        return BindResult(False, "群号格式错误")
    group_id = str(
        getattr(message_context, "group_id", "")
        or getattr(message_context, "bind_group_code", "")
    ).strip()
    if not group_id:
        return BindResult(False, "群身份未建立")
    result = bind_group(group_id=group_id, qq_group_id=command.qq)
    return _binding_result(result, command)


def _execute_user(command: BindCommand, message_context: object) -> BindResult:
    if not command.target:
        return BindResult(False, "缺少目标")
    # 只读解析：不 ensure_account，不为 @ 到的 openid 新建账号。
    internal_id = resolve_account_internal_id(identifier=command.target)
    if not internal_id:
        return BindResult(False, "目标用户不存在")
    mismatch = _mention_mismatch(internal_id, message_context)
    if mismatch is not None:
        return mismatch
    if command.pending:
        return BindResult(True, "待补QQ号", target=command.target)
    if not QQ_PATTERN.fullmatch(command.qq):
        return BindResult(False, "QQ号格式错误")
    existing = resolve_account_qq(internal_id=internal_id)
    if existing and existing != command.qq:
        return BindResult(False, "目标已有绑定")
    result = bind_qq(internal_id=internal_id, qq_uin=command.qq)
    return _binding_result(result, command, internal_id=internal_id)


def _mention_mismatch(
    internal_id: str, message_context: object
) -> BindResult | None:
    """有真实 @ 时，命令目标必须能落到某个被 @ 的账号。"""

    mentions = tuple(
        str(item).strip()
        for item in (getattr(message_context, "mention_ids", ()) or ())
        if str(item).strip()
    )
    if not mentions:
        return None
    mentioned: list[str] = []
    for mention in mentions:
        value = resolve_account_internal_id(identifier=mention)
        if value and value not in mentioned:
            mentioned.append(value)
    # 机器人自己的 mention 解析不到账号，按钮复制出来的命令很容易带上它；
    # 没有任何“可解析的真实目标”时按无 @ 处理，不能因此拒绝主人补号。
    if not mentioned:
        return None
    if internal_id not in mentioned:
        return BindResult(False, "提及不一致")
    return None


def _binding_result(
    result: object, command: BindCommand, *, internal_id: str = "",
) -> BindResult:
    if not isinstance(result, dict):
        return BindResult(False, "服务不可用")
    if result.get("ok"):
        reason: BindReason = "群号已绑定" if command.kind == "bq" else "QQ号已绑定"
        return BindResult(True, reason, target=internal_id, number=command.qq)
    reason = str(result.get("reason") or "")
    if reason in {"qq_other_account", "qq_group_other_group", "unique_conflict"}:
        return BindResult(False, "群号冲突" if command.kind == "bq" else "QQ号冲突")
    if reason == "account_not_found":
        return BindResult(False, "目标账号不存在")
    if reason == "group_not_found":
        return BindResult(False, "当前群不存在")
    return BindResult(False, "绑定失败")


__all__ = [
    "BR_AT_PATTERN",
    "BindCommand",
    "BindResult",
    "QQ_PATTERN",
    "execute",
    "is_owner",
    "owner_internal_ids",
    "parse_group_command",
    "parse_user_command",
]
