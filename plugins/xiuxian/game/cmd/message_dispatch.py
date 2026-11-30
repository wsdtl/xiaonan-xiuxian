"""新消息体系的发送入口：玩家回包、raw / 模板消息直发。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

from launch.adapter import MENTION_NONE, current_message_context
from launch.adapter.context import CONVERSATION_GROUP
from message import (
    RawImage,
    RawMedia,
    RawText,
    RenderedTemplate,
    send,
)
from message.contracts import ActionCall, Header, SendAction
from message.md_templates import markdown_literal
from plugins.xiuxian.game.md_branch import load_branch

from .exits import validate_exit_key


def binding_actions(
    enabled: bool = True,
    header: Header | None = None,
) -> tuple[SendAction, ...]:
    """未绑定字段的无边框 callback 按钮。

    按钮只负责回一条可复制命令，真正的绑定由主人补齐群号/QQ 号后再次发送。
    私聊不显示（br/bq 仅群聊），已绑定字段不显示；人物头关掉时不追加按钮——
    头部不再展示展示码，点了也对不上号。
    """

    if header is not None and not header.enabled:
        enabled = False
    if not enabled:
        return ()
    context = current_message_context()
    if context is None:
        return ()
    if getattr(context, "conversation_type", "") != CONVERSATION_GROUP:
        return ()
    actions: list[SendAction] = []
    group_code = str(getattr(context, "bind_group_code", "") or "").strip()
    if group_code and not bool(getattr(context, "bind_group", False)):
        actions.append(
            SendAction(
                "bind.group",
                group_code,
                "bq",
                behavior="callback",
                style="secondary",
            )
        )
    user_code = str(getattr(context, "bind_user_code", "") or "").strip()
    if user_code and not bool(getattr(context, "bind_user", False)):
        actions.append(
            SendAction(
                f"bind.user.{user_code}",
                user_code,
                f"br {user_code}",
                behavior="callback",
                style="secondary",
            )
        )
    return tuple(actions)


async def render_player_identity(game_user_id: str) -> str:
    """用公开人物资料渲染消息头的第一段。"""

    from plugins.xiuxian.game.app import current_game_services

    try:
        overview = current_game_services().features.chakan_juese
        profile = await overview.public_profile(game_user_id)
    except Exception:  # noqa: BLE001 - 资料查询失败时继续回复
        profile = None
    if profile is None:
        return "未建档"
    return f"{markdown_literal(profile.name)} Lv.{profile.level}"


async def player_header(
    game_user_id: str,
    *,
    context: object | None = None,
    enabled: bool = True,
) -> Header:
    """组合人物模板和当前上下文提供的消息头。"""

    current = context if context is not None else current_message_context()
    code = str(getattr(current, "display_code", "") or "").strip()
    return Header(
        enabled=enabled,
        before=await render_player_identity(game_user_id),
        code=code,
        after="",
    )


async def send_player_message(
    message: RawImage | RawMedia | RawText | RenderedTemplate,
    *,
    header: Header | None = None,
    mention: str | None = None,
    is_log: bool = True,
    request_id: object | None = None,
) -> bool:
    """用通用消息协议发送玩家回包。

    所有直发默认不 @：模板第一行已有人物昵称，raw 由调用方决定。
    传 header 时由消息协议处理头部。
    """

    return await send(
        message,
        header=header,
        mention=MENTION_NONE if mention is None else mention,
        is_log=is_log,
        request_id=request_id,
    )


async def send_player_markdown(
    values: Mapping[str, object],
    *,
    exit_key: str,
    actions: tuple[SendAction, ...] = (),
    calls: Mapping[str, ActionCall] | None = None,
    header: Header | None = None,
    mention: str | None = None,
    is_log: bool = True,
    request_id: object | None = None,
    use_exit_fallback: bool = False,
) -> bool:
    """按同一个出口键渲染正文并选择动作。"""

    context = current_message_context()
    if context is None:
        raise RuntimeError("玩家消息缺少当前消息上下文")
    resolved_header = (
        header
        if header is not None
        else await player_header(context.game_user_id, context=context)
    )
    return await send_player_message(
        build_player_markdown(
            values, exit_key, resolved_header,
            actions=actions, calls=calls, use_exit_fallback=use_exit_fallback,
        ),
        header=resolved_header,
        mention=mention,
        is_log=is_log,
        request_id=request_id,
    )


def _interaction_key(action: SendAction) -> tuple[str, str, str, frozenset[str], bool]:
    return (
        action.behavior, action.data, action.permission,
        frozenset(action.specified_user_ids), action.reply,
    )


def build_player_markdown(
    values: Mapping[str, object],
    exit_key: str,
    header: Header,
    *,
    actions: tuple[SendAction, ...] = (),
    calls: Mapping[str, ActionCall] | None = None,
    use_exit_fallback: bool = False,
) -> RawImage | RawMedia | RawText | RenderedTemplate:
    """构建同名回包及其模板动作。"""
    validate_exit_key(exit_key)
    template = load_branch(exit_key)
    render_values = {**values, "页面动作": actions}
    message = template.render_message(
        render_values,
        sources={
            "binding": binding_actions(header=header) if template.kind == "markdown" else (),
            "actions": actions,
        },
        use_exit_fallback=use_exit_fallback,
        calls=calls,
    )
    if not isinstance(message, RenderedTemplate):
        return message
    combined: dict[str, SendAction] = {}
    interactions: set[tuple[str, str, str, frozenset[str], bool]] = set()
    for action in message.actions:
        key = _interaction_key(action)
        if action.action_id in combined or key in interactions:
            continue
        combined[action.action_id] = action
        interactions.add(key)
    return replace(message, actions=tuple(combined.values()))
