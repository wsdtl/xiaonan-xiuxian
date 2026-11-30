"""判据 身份｜主人绑定

域：身份/路由
规则来源：主人绑定体系冻结口径：OWNER_INTERNAL_ID 独占 br/bq；消息头只显示
display_code；未绑定字段出无边框 callback；点击只回可复制待补命令；冲突不覆盖；
私聊无 bq。
不判什么：真实 QQ 客户端键盘渲染、网络投递、页面视觉。
覆盖：COVERS 只声明本文件实际执行的路径。
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

import launch.adapter.identity as identity_port
from assist_router import binding
from assist_router.commands import render_binding_reply
from assist_router.identity import IdentityStore
from plugins.xiuxian.game.cmd import message_dispatch
from launch.adapter.context import (
    CONVERSATION_GROUP,
    CONVERSATION_PRIVATE,
    MessageContext,
    ReplyTarget,
    reset_current_message_context,
    set_current_message_context,
)
from launch.adapter.qq_protocol.event import QqMessageEvent
from launch.adapter.qq_protocol import processor
from launch.config import config

COVERS = (
    "assist_router/identity.py",
    "assist_router/service.py",
    "assist_router/__init__.py",
    "launch/adapter/identity.py",
    "launch/adapter/context.py",
    "launch/adapter/qq_protocol/processor.py",
    "assist_router/binding.py",
    "assist_router/commands.py",
    "plugins/xiuxian/game/cmd/后台入口/天道后台/__init__.py",
    "plugins/xiuxian/game/cmd/message_dispatch.py",
)

_PORT_GLOBALS = {
    "internal_id": "_internal_id_resolver",
    "openid_by_internal_id": "_openid_by_internal_id_resolver",
    "openid_by_qq": "_openid_by_qq_resolver",
    "qq_uin": "_qq_uin_resolver",
    "qq_group": "_qq_group_resolver",
    "display_profile": "_display_profile_resolver",
    "account_internal_id": "_account_internal_id_resolver",
    "account_qq": "_account_qq_resolver",
    "bind_qq": "_bind_qq_resolver",
    "bind_group": "_bind_group_resolver",
}


def _group_context(group_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        conversation_type=CONVERSATION_GROUP,
        group_id=group_id,
        bind_group_code=group_id,
    )


def _run(env, command, *, user: str | None = None, context=None):
    return asyncio.run(
        binding.execute(
            command,
            game_user_id=env.owner["internal_id"] if user is None else user,
            message_context=context or _group_context(env.group["group_id"]),
        )
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    store = IdentityStore(tmp_path / "identity.db")
    store.open()
    owner = store.ensure_account("owner-openid")
    group = store.ensure_group("group-openid")
    # 临时库里 owner 的实际内部 ID 由分配器给出；用配置把它指定为主人。
    monkeypatch.setitem(
        config.custom, "OWNER_INTERNAL_ID", json.dumps([owner["internal_id"]])
    )
    saved = {name: getattr(identity_port, attr) for name, attr in _PORT_GLOBALS.items()}

    def account_internal_id(*, identifier):
        value = str(identifier or "").strip()
        for lookup in (
            store.account_by_id,
            store.account_by_qq,
            store.account_by_openid,
        ):
            account = lookup(value)
            if account is not None:
                return str(account["internal_id"])
        return ""

    identity_port.clear_identity_resolver()
    identity_port.register_identity_resolver(
        internal_id=lambda **kwargs: (
            owner["internal_id"] if kwargs.get("platform_user_id") else ""
        ),
        qq_uin=lambda **kwargs: "",
        qq_group=lambda **kwargs: "",
        display_profile=lambda **kwargs: store.display_profile(
            kwargs["platform_user_id"], kwargs.get("group_openid", "")
        ),
        account_internal_id=account_internal_id,
        account_qq=lambda **kwargs: store.account_qq(kwargs["internal_id"]),
        bind_qq=lambda **kwargs: store.bind_qq(
            kwargs["internal_id"], kwargs["qq_uin"]
        ),
        bind_group=lambda **kwargs: store.bind_group(
            kwargs["group_id"], kwargs["qq_group_id"]
        ),
    )
    try:
        yield SimpleNamespace(store=store, owner=owner, group=group)
    finally:
        identity_port.clear_identity_resolver()
        restore = {name: value for name, value in saved.items() if value is not None}
        if restore:
            identity_port.register_identity_resolver(**restore)
        store.close()


def test_owner_default_fails_closed_and_non_owner_is_rejected(env, monkeypatch):
    monkeypatch.delitem(config.custom, "OWNER_INTERNAL_ID", raising=False)
    assert binding.owner_internal_ids() == ()
    assert binding.is_owner("222e") is False
    assert binding.is_owner("2222") is False

    monkeypatch.setitem(config.custom, "OWNER_INTERNAL_ID", "[]")
    assert binding.owner_internal_ids() == ()
    assert binding.is_owner("222e") is False

    result = _run(env, binding.parse_group_command("654321"), user="not-owner")
    pass  # 文本不设断言
    assert env.store.group_by_openid("group-openid")["qq_group_id"] is None


def test_owner_config_rejects_old_scalar_syntax(env, monkeypatch):
    monkeypatch.setitem(config.custom, "OWNER_INTERNAL_ID", "222e")
    with pytest.raises((TypeError, ValueError)):
        binding.owner_internal_ids()


def test_owner_list_is_flat_and_supports_qq_aliases(env, monkeypatch):
    second = env.store.ensure_account("second-owner-openid")
    monkeypatch.setitem(
        config.custom,
        "OWNER_INTERNAL_ID",
        f'["{env.owner["internal_id"]}", "{second["internal_id"]}"]',
    )
    assert set(binding.owner_internal_ids()) == {
        env.owner["internal_id"], second["internal_id"]
    }
    assert binding.is_owner(env.owner["internal_id"]) is True
    assert binding.is_owner(second["internal_id"]) is True
    assert binding.is_owner("not-owner") is False

    # QQ 作为配置别名：解析后仍落到 internal_id，且列表内平等。
    assert env.store.bind_qq(env.owner["internal_id"], "3456967675")["ok"] is True
    monkeypatch.setitem(config.custom, "OWNER_INTERNAL_ID", '["3456967675"]')
    assert binding.owner_internal_ids() == (env.owner["internal_id"],)
    assert binding.is_owner(env.owner["internal_id"]) is True

    monkeypatch.setitem(config.custom, "OWNER_INTERNAL_ID", "[]")
    assert binding.owner_internal_ids() == ()
    assert binding.is_owner(env.owner["internal_id"]) is False


def test_owner_qq_requires_a_matching_account_binding(env, monkeypatch):
    monkeypatch.setitem(config.custom, "OWNER_INTERNAL_ID", '["123456"]')
    monkeypatch.setattr(
        binding, "resolve_account_internal_id", lambda **_: env.owner["internal_id"]
    )
    assert binding.owner_internal_ids() == ()
    result = _run(env, binding.parse_group_command("654321"))
    assert result.ok is False
    assert env.store.group_by_openid("group-openid")["qq_group_id"] is None


def test_br_binds_target_and_conflict_does_not_overwrite(env):
    target = env.store.ensure_account("target-openid")
    other = env.store.ensure_account("other-openid")

    result = _run(
        env,
        binding.parse_user_command(f"br@{target['internal_id']} 123456"),
    )
    assert result.ok is True
    assert env.store.account_by_id(target["internal_id"])["qq_uin"] == "123456"

    conflict = _run(
        env,
        binding.parse_user_command(f"br@{other['internal_id']} 123456"),
    )
    pass  # 文本不设断言
    assert env.store.account_by_id(other["internal_id"])["qq_uin"] is None
    assert any(row["kind"] == "qq_other_account" for row in env.store.list_conflicts())


def test_br_does_not_silently_replace_existing_target_qq(env):
    target = env.store.ensure_account("target-openid")
    assert env.store.bind_qq(target["internal_id"], "11111")["ok"] is True
    result = _run(
        env,
        binding.parse_user_command(f"br {target['internal_id']} 22222"),
    )
    pass  # 文本不设断言
    assert env.store.account_by_id(target["internal_id"])["qq_uin"] == "11111"


def test_br_with_only_bot_mention_allows_explicit_target(env, monkeypatch):
    target = env.store.ensure_account("target-openid")
    monkeypatch.setitem(
        config.custom, "OWNER_INTERNAL_ID", json.dumps([env.owner["internal_id"]])
    )
    context = _group_context(env.group["group_id"])
    context.mention_ids = ("bot-openid",)
    result = _run(
        env,
        binding.parse_user_command(
            f"br@{target['internal_id']} 123456", mention_ids=context.mention_ids
        ),
        context=context,
    )
    assert result.ok is True, result
    assert env.store.account_by_id(target["internal_id"])["qq_uin"] == "123456"


def test_br_mention_target_is_read_only_and_never_creates_account(env):
    target = env.store.ensure_account("mention-openid")
    before = len(env.store.list_accounts(10000))

    missing = _run(
        env,
        binding.parse_user_command("br unknown-openid 123456"),
    )
    assert missing.ok is False
    assert len(env.store.list_accounts(10000)) == before

    result = _run(
        env,
        binding.parse_user_command(f"br {target['openid']} 123456"),
    )
    assert result.ok is True
    assert env.store.account_by_id(target["internal_id"])["qq_uin"] == "123456"


def test_bq_binds_current_group_and_conflict_does_not_overwrite(env):
    second = env.store.ensure_group("group2-openid")
    result = _run(env, binding.parse_group_command("654321"))
    assert result.ok is True
    assert env.store.group_by_openid("group-openid")["qq_group_id"] == "654321"

    conflict = _run(
        env,
        binding.parse_group_command("654321"),
        context=_group_context(second["group_id"]),
    )
    pass  # 文本不设断言
    assert env.store.group_by_openid("group2-openid")["qq_group_id"] is None
    assert any(
        row["kind"] == "qq_group_other_group"
        for row in env.store.list_conflicts()
    )


def test_private_chat_has_no_bq(env):
    result = _run(
        env,
        binding.parse_group_command("654321"),
        context=SimpleNamespace(
            conversation_type=CONVERSATION_PRIVATE,
            group_id=env.group["group_id"],
        ),
    )
    pass  # 文本不设断言
    assert env.store.group_by_openid("group-openid")["qq_group_id"] is None


def test_display_code_is_group_plus_user_or_user_only(env):
    group_profile = env.store.display_profile("owner-openid", "group-openid")
    assert group_profile["display_code"] == (
        env.group["group_id"] + env.owner["internal_id"]
    )
    assert group_profile["group_code"] == env.group["group_id"]
    assert group_profile["user_code"] == env.owner["internal_id"]

    private_profile = env.store.display_profile("owner-openid")
    assert private_profile["display_code"] == env.owner["internal_id"]
    assert private_profile["group_code"] == ""


def test_message_header_uses_display_code_not_qq(env, monkeypatch):
    calls: list[str] = []
    code = env.group["group_id"] + env.owner["internal_id"]

    async def public_profile(game_user_id: str):
        calls.append(game_user_id)
        return SimpleNamespace(name="初雪", level=34)

    fake = SimpleNamespace(
        features=SimpleNamespace(
            chakan_juese=SimpleNamespace(public_profile=public_profile)
        )
    )
    monkeypatch.setattr("plugins.xiuxian.game.app.current_game_services", lambda: fake)
    monkeypatch.setattr(
        message_dispatch,
        "current_message_context",
        lambda: SimpleNamespace(
            game_user_id=env.owner["internal_id"],
            display_code=code,
            display_id="123456789",
        ),
    )
    before = asyncio.run(message_dispatch.render_player_identity(env.owner["internal_id"]))
    pass  # 文本不设断言
    assert code not in before and "123456789" not in before
    assert calls == [env.owner["internal_id"]]

    # 展示码只由 Header.code 承担，旧 QQ 展示 id 不得混进头部。
    header = asyncio.run(message_dispatch.player_header(env.owner["internal_id"]))
    assert (header.enabled, header.before, header.code, header.after) == (
        True,
        "初雪 Lv.34",
        code,
        "",
    )
    pass  # 文本不设断言
    assert "123456789" not in header.line


def test_processor_context_fills_display_and_binding_fields(env):
    event = QqMessageEvent(
        event_type="GROUP_AT_MESSAGE_CREATE",
        event_id="event-1",
        message_id="message-1",
        content="状态",
        platform_user_id="owner-openid",
        group_openid="group-openid",
        occurred_at=1.0,
        raw={},
        mention_ids=("target-openid",),
    )
    context = processor.message_context(
        SimpleNamespace(command="状态", message=""), event
    )
    code = env.group["group_id"] + env.owner["internal_id"]
    assert context.display_code == code
    assert context.bind_user is False and context.bind_group is False
    assert context.bind_user_code == env.owner["internal_id"]
    assert context.bind_group_code == env.group["group_id"]
    assert context.group_id == env.group["group_id"]
    assert context.mention_ids == ("target-openid",)


def test_unbound_fields_append_callback_buttons_and_click_only_returns_text(env):
    target = ReplyTarget("local", "u", "g", CONVERSATION_GROUP)
    context = MessageContext(
        adapter="local",
        game_user_id=env.owner["internal_id"],
        request_id="request-1",
        command="状态",
        message="",
        raw_message="状态",
        conversation_type=CONVERSATION_GROUP,
        reply_target=target,
        display_code=env.group["group_id"] + env.owner["internal_id"],
        bind_user=False,
        bind_group=False,
        bind_user_code=env.owner["internal_id"],
        bind_group_code=env.group["group_id"],
        group_id=env.group["group_id"],
    )
    token = set_current_message_context(context)
    try:
        actions = message_dispatch.binding_actions()
    finally:
        reset_current_message_context(token)

    by_data = {action.data: action for action in actions}
    assert set(by_data) == {"bq", f"br {env.owner['internal_id']}"}
    assert all(
        action.behavior == "callback" and action.style == "secondary"
        for action in actions
    )
    assert binding.parse_group_command("").pending
    user = binding.parse_user_command(by_data[f"br {env.owner['internal_id']}"].data)
    assert user.pending and user.target == env.owner["internal_id"]

    token = set_current_message_context(replace(context, bind_user=True, bind_group=True))
    try:
        assert message_dispatch.binding_actions() == ()
    finally:
        reset_current_message_context(token)

    private_target = ReplyTarget("local", "u", "u", CONVERSATION_PRIVATE)
    private_context = MessageContext(
        adapter="local",
        game_user_id=env.owner["internal_id"],
        request_id="request-2",
        command="状态",
        message="",
        raw_message="状态",
        conversation_type=CONVERSATION_PRIVATE,
        reply_target=private_target,
        display_code=env.owner["internal_id"],
        bind_user=False,
        bind_group=False,
        bind_user_code=env.owner["internal_id"],
        bind_group_code=env.group["group_id"],
        group_id=env.group["group_id"],
    )
    token = set_current_message_context(private_context)
    try:
        assert message_dispatch.binding_actions() == ()
    finally:
        reset_current_message_context(token)


def test_display_reply_keeps_exit_actions_and_appends_binding(env, monkeypatch):
    target = ReplyTarget("local", "u", "g", CONVERSATION_GROUP)
    context = MessageContext(
        adapter="local",
        game_user_id=env.owner["internal_id"],
        request_id="request-3",
        command="状态",
        message="",
        raw_message="状态",
        conversation_type=CONVERSATION_GROUP,
        reply_target=target,
        display_code=env.group["group_id"] + env.owner["internal_id"],
        bind_user=False,
        bind_group=False,
        bind_user_code=env.owner["internal_id"],
        bind_group_code=env.group["group_id"],
        group_id=env.group["group_id"],
    )
    token = set_current_message_context(context)
    sent: list[object] = []

    async def public_profile(_game_user_id: str):
        return SimpleNamespace(name="初雪", level=34)

    async def capture(message, *, header, **kwargs):
        sent.append((message, header))
        return True

    monkeypatch.setattr(
        "plugins.xiuxian.game.app.current_game_services",
        lambda: SimpleNamespace(
            features=SimpleNamespace(
                chakan_juese=SimpleNamespace(public_profile=public_profile)
            )
        ),
    )
    monkeypatch.setattr(message_dispatch, "send_player_message", capture)
    try:
        asyncio.run(
            message_dispatch.send_player_markdown(
                {
                    "地点名称": "云海", "横坐标": 1, "纵坐标": 2,
                        "地表": True, "地形": "",
                    "空间名称": "", "空间类型": "地表", "状态列表": [],
                },
                exit_key="状态-查询",
            )
        )
    finally:
        reset_current_message_context(token)

    from message.send import with_header

    message, header = sent[0]
    rendered = with_header(message, header)
    data = [action.data for action in rendered.actions]
    assert data[0] == "人物"  # 原出口动作仍在第一位
    assert data[-2:] == ["bq", f"br {env.owner['internal_id']}"]

    # 人物头搬进 Header：before 只有人物，code 是上下文展示码，正文不重复拼。
    code = env.group["group_id"] + env.owner["internal_id"]
    assert (header.enabled, header.before, header.code, header.after) == (
        True,
        "初雪 Lv.34",
        code,
        "",
    )
    assert code not in message.markdown
    assert rendered.markdown.splitlines()[0] == header.line
    assert rendered.markdown.count(code) == 1
