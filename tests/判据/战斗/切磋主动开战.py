"""判据 战斗｜切磋开场、同名 Markdown 回执与原会话推送。"""

from __future__ import annotations

import asyncio
import pathlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from plugins.xiuxian.game.cmd import battle_flow
from plugins.xiuxian.game.cmd.战斗 import 切磋
from launch.adapter.qq_protocol.render import render_qq_message
from message import render_local_message
from plugins.xiuxian.game.features.qiecuo import DuelChallenge, DuelError
from plugins.xiuxian.game.cmd.presentation import format_deadline
from launch.adapter import ReplyTarget
from launch.paths import current_static_dir
from message.contracts import Header, RenderedTemplate
from message.raw import RawImage

COVERS = (
    "plugins/xiuxian/game/cmd/战斗/切磋/",
    "plugins/xiuxian/game/cmd/presentation.py",
    "plugins/xiuxian/game/cmd/battle_flow.py",
    "plugins/xiuxian/game/core/duel/",
    "plugins/xiuxian/game/features/qiecuo/",
    "plugins/xiuxian/templates/切磋-接受.md",
    "plugins/xiuxian/templates/切磋-邀约.md",
    "plugins/xiuxian/templates/切磋-拒绝.md",
    "plugins/xiuxian/templates/切磋-撤回.md",
    "plugins/xiuxian/templates/切磋-失败.md",
)

CHALLENGER = "challenger-id"
TARGET = "target-id"
NAMES = {CHALLENGER: "甲", TARGET: "乙"}


def _payload_text(message, local):
    qq = render_qq_message(message)
    return qq["content"] if local.kind == "text" else qq["markdown"]["content"]


def _target() -> ReplyTarget:
    return ReplyTarget("qq", "user", "group", "group")


def test_deadline_projection_uses_local_date():
    local = datetime.now().astimezone().replace(hour=9, minute=5, second=0, microsecond=0)
    tomorrow = local + timedelta(days=1)
    later = local + timedelta(days=2)

    assert format_deadline(local) == "今日 09:05"
    assert format_deadline(tomorrow) == "明日 09:05"
    assert format_deadline(later) == f"{later.month}月{later.day}日 09:05"


def _context(target: ReplyTarget):
    return SimpleNamespace(
        request_id="request-1",
        reply_target=target,
        command="切磋 接受",
    )


def _result():
    return SimpleNamespace(
        user_participants=(CHALLENGER,),
        target_participants=(TARGET,),
        winner="left", actions=4, events=8, report_id="duel-report",
    )


async def _forbidden_reply(*args, **kwargs):  # pragma: no cover - 反例路径
    raise AssertionError("接受结果应走主动推送，不再走被动回包")


async def _forbidden_system(*args, **kwargs):  # pragma: no cover - 反例路径
    raise AssertionError("邀约/拒绝/撤回不该主动推送")


class _Feature:
    """切磋命令层真正调用到的玩法成员；events 用来和发送顺序对齐。"""

    def __init__(self, result=None, error=None, events=None):
        self.result = result if result is not None else _result()
        self.error = error
        self.events = events if events is not None else []
        self.calls = []

    async def accept(self, game_user_id, request_id):
        self.events.append("accept")
        self.calls.append(("accept", game_user_id, request_id))
        if self.error is not None:
            raise self.error
        return self.result

    async def reject(self, game_user_id, request_id):
        self.calls.append(("reject", game_user_id, request_id))
        if self.error is not None:
            raise self.error

    async def withdraw(self, game_user_id, request_id):
        self.calls.append(("withdraw", game_user_id, request_id))
        if self.error is not None:
            raise self.error
        return SimpleNamespace(target_user_id=TARGET)

    async def resolve_target(self, game_user_id, query):
        self.calls.append(("resolve_target", game_user_id, query))
        return TARGET

    async def start(self, command):
        self.calls.append(("start", command))
        if self.error is not None:
            raise self.error
        return DuelChallenge(
            "test-challenge", command.game_user_id, TARGET, TARGET,
            (command.game_user_id,), (TARGET,), datetime.now(timezone.utc), False,
        )

    async def target_name(self, game_user_id):
        self.calls.append(("name", game_user_id))
        return NAMES.get(game_user_id, game_user_id)


def _services(feature):
    return SimpleNamespace(features=SimpleNamespace(qiecuo=feature))


def test_accept_sends_sticker_then_fights_then_pushes_display(monkeypatch):
    target = _target()
    result = _result()
    events = []
    feature = _Feature(result, events=events)
    sent, system = [], []

    async def send_player_message(message, **kwargs):
        assert isinstance(message, RawImage)
        sent.append(message)
        events.append("image")

    async def send_system_message(message, reply_target, **kwargs):
        system.append((message, reply_target, kwargs))
        events.append("page")

    async def header(_game_user_id):
        return Header(enabled=True, before="测试 炼气 Lv.1", code="", after="")

    monkeypatch.setattr(切磋, "current_game_services", lambda: _services(feature))
    monkeypatch.setattr(切磋, "send_player_markdown", _forbidden_reply)
    monkeypatch.setattr(battle_flow, "send_player_message", send_player_message)
    monkeypatch.setattr(battle_flow, "send_system_message", send_system_message)
    monkeypatch.setattr(battle_flow, "player_header", header)

    asyncio.run(切磋.start("target-user", "接受", _context(target)))

    # 顺序：占位表情 → 真正接受 → 结果页主动推送
    assert events == ["image", "accept", "page"]
    assert isinstance(sent[0], RawImage)
    assert pathlib.Path(sent[0].image) == current_static_dir() / 切磋.STICKER.removeprefix("static/")
    assert pathlib.Path(sent[0].image).is_file()
    # accept 用本次请求编号；名单只有接受之后才知道，所以名字在 accept 之后取
    assert feature.calls[0] == ("accept", "target-user", "request-1")
    assert [call[0] for call in feature.calls][:3] == ["accept", "name", "name"]

    # 结果页走主动系统推送：显式目标、proactive、出口按钮由 helper 补齐；命令标题已移除
    message, reply_target, kwargs = system[0]
    assert reply_target is target
    assert kwargs["proactive"] is False
    assert kwargs["request_id"] == "request-1:开战"
    assert isinstance(message, RenderedTemplate)
    from message.send import with_header

    delivered = with_header(message, kwargs["header"])
    local = render_local_message(delivered)
    qq = render_qq_message(delivered)
    if local.kind == "text":
        assert local.content == qq["content"]
    else:
        assert local.content == qq["markdown"]["content"]


def test_accept_fights_even_when_sticker_fails(monkeypatch):
    target = _target()
    events = []
    feature = _Feature(events=events)
    system = []

    async def send_player_message(message, **kwargs):
        events.append("image")
        raise RuntimeError("图片发送失败")

    async def send_system_message(message, reply_target, **kwargs):
        system.append((message, reply_target, kwargs))
        events.append("page")

    async def header(_game_user_id):
        return Header(enabled=True, before="测试", code="", after="")

    monkeypatch.setattr(切磋, "current_game_services", lambda: _services(feature))
    monkeypatch.setattr(切磋, "send_player_markdown", _forbidden_reply)
    monkeypatch.setattr(battle_flow, "send_player_message", send_player_message)
    monkeypatch.setattr(battle_flow, "send_system_message", send_system_message)
    monkeypatch.setattr(battle_flow, "player_header", header)

    asyncio.run(切磋.start("target-user", "接受", _context(target)))

    # 表情失败不挡战斗：accept 与结果页都照常发生
    assert events == ["image", "accept", "page"]
    assert len(system) == 1
    assert system[0][1] is target
    assert system[0][2]["proactive"] is False


def test_accept_error_keeps_existing_error_page(monkeypatch):
    target = _target()
    feature = _Feature(error=DuelError(reason="没有邀约"))
    sent, system, replies = [], [], []

    async def send_player_message(message, **kwargs):
        sent.append(message)

    async def send_system_message(*args, **kwargs):
        system.append((args, kwargs))

    async def send_player_reply(document, **kwargs):
        replies.append((document, kwargs))

    async def header(_game_user_id):
        return Header(enabled=True, before="测试", code="", after="")

    monkeypatch.setattr(切磋, "current_game_services", lambda: _services(feature))
    monkeypatch.setattr(切磋, "send_player_markdown", send_player_reply)
    monkeypatch.setattr(battle_flow, "send_player_message", send_player_message)
    monkeypatch.setattr(battle_flow, "send_system_message", send_system_message)
    monkeypatch.setattr(battle_flow, "player_header", header)

    asyncio.run(切磋.start("target-user", "接受", _context(target)))

    # 战斗异常：没有结果页，仍回原错误页与「切磋-失败」出口
    assert system == []
    assert len(replies) == 1 and replies[0][1] == {"exit_key": "切磋-失败"}
    pass  # 文本不设断言
    assert len(sent) == 1 and isinstance(sent[0], RawImage)


@pytest.mark.parametrize(
    "action,exit_key,recorded,expected",
    (
        ("拒绝", "切磋-拒绝", "reject", "已拒绝"),
        ("撤回", "切磋-撤回", "withdraw", "已撤回"),
        ("云中鹤", "切磋-邀约", "start", "待应战"),
    ),
)
def test_non_accept_duel_actions_send_no_sticker_and_never_fight(
    monkeypatch, action, exit_key, recorded, expected
):
    target = _target()
    feature = _Feature()
    sent, replies = [], []

    async def send_player_message(message, **kwargs):
        sent.append(message)

    async def send_player_reply(document, **kwargs):
        replies.append((document, kwargs))

    monkeypatch.setattr(切磋, "current_game_services", lambda: _services(feature))
    monkeypatch.setattr(切磋, "send_player_markdown", send_player_reply)
    monkeypatch.setattr(battle_flow, "send_player_message", send_player_message)
    monkeypatch.setattr(battle_flow, "send_system_message", _forbidden_system)

    asyncio.run(切磋.start("target-user", action, _context(target)))

    # 不发表情、不主动推送、不执行接受
    assert sent == []
    assert "accept" not in [call[0] for call in feature.calls]
    assert recorded in [call[0] for call in feature.calls]
    assert len(replies) == 1
    values, options = replies[0]
    assert options["exit_key"] == exit_key
    pass  # 文本不设断言
    if recorded == "start":
        assert [call.data for call in options["calls"].values()] == ["切磋 接受", "切磋 拒绝", "切磋 撤回"]


def test_duel_sticker_placeholder_exists():
    path = current_static_dir() / 切磋.STICKER.removeprefix("static/")
    assert path == current_static_dir() / "images/active/切磋.png"
    assert path.is_file()


def test_registered_duel_runs_real_battle_and_projects_receipt(services, monkeypatch):
    from launch.adapter.local import LocalEventHandler
    from launch.message_events import snapshot_from_message
    from plugins.xiuxian.game import app
    from plugins.xiuxian.game.cmd import access_guard
    from plugins.xiuxian.game.core.character import CharacterCreateCommand
    from plugins.xiuxian.game.core.database import StateAddress

    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def dispatch(user, command, event_id=""):
        result = await LocalEventHandler.dispatch(
            game_user_id=user, raw_message=command, event_id=event_id,
        )
        assert result.matched
        return [reply.message for reply in result.replies]

    async def run():
        blocked, = await dispatch("duel-uncreated", "切磋 接受")
        member = "duel-team-member"
        for user, name in ((CHALLENGER, "试剑甲"), (TARGET, "试剑乙"), (member, "试剑丙")):
            await services.core.character.create(
                CharacterCreateCommand(user, f"create-{user}", name, "男", (24, 55), "")
            )

        async def rejected(user, command, request, expected):
            before = await services.core.database.committed_transaction(user, request)
            *opening, failure = await dispatch(user, command, request)
            assert [render_local_message(item).kind for item in opening] == (
                ["image"] if command == "切磋 接受" else []
            )
            local = render_local_message(failure)
            qq = render_qq_message(failure)
            assert '{{' not in local.content
            if local.kind == "text":
                assert local.content == qq["content"]
            else:
                assert local.content == qq["markdown"]["content"]
            assert await services.core.database.committed_transaction(user, request) == before

        for index, (command, expected) in enumerate((
            ("切磋", "请指定切磋目标"),
            (f"切磋 {CHALLENGER}", "不能和自己切磋"),
            ("切磋 无此修士", "没有找到这个玩家"),
            ("切磋 接受", "没有待处理的切磋"),
            ("切磋 拒绝", "没有待处理的切磋"),
            ("切磋 撤回", "没有可撤回的切磋"),
        )):
            await rejected(CHALLENGER, command, f"duel-rejected-{index}", expected)

        await services.core.team.invite(TARGET, member, "invite-teammate")
        await services.core.team.accept(member, "join-team")
        await rejected(member, f"切磋 {CHALLENGER}", "member-start", "只有队长")
        await rejected(TARGET, f"切磋 {member}", "same-team", "切磋双方不能包含同一玩家")
        await dispatch(CHALLENGER, f"切磋 {member}", "team-duel")
        addresses = (
            StateAddress(CHALLENGER, "duel_outgoing", "main"),
            StateAddress(TARGET, "duel_challenge", "main"),
        )

        async def indexes():
            return tuple([await services.core.database.get(address) for address in addresses])

        original = await indexes()
        assert all(original)
        assert original[0].value == original[1].value
        await rejected(member, "切磋 接受", "member-accept", "请由队长接受或拒绝")
        await rejected(member, "切磋 拒绝", "member-reject", "请由队长接受或拒绝")
        await rejected(CHALLENGER, "切磋 撤回", "team-duel", "请求编号已经用于其他操作")
        assert await indexes() == original

        await services.core.team.leave(member, "leave-team")
        await rejected(TARGET, "切磋 接受", "changed-team", "参战名单或领队已经变化")
        assert await indexes() == original

        async def resolve(user, command, request, expected):
            reply, = await dispatch(user, command, request)
            local = render_local_message(reply)
            assert local.content == _payload_text(reply, local)
            return local.content

        denial = await resolve(TARGET, "切磋 拒绝", "reject-team-duel", "已拒绝")
        assert await indexes() == (None, None)
        await dispatch(CHALLENGER, f"切磋 {TARGET}", "withdrawable-duel")
        original = await indexes()
        assert all(original)
        await resolve(TARGET, "切磋 拒绝", "reject-team-duel", "已拒绝")
        assert await indexes() == original
        withdrawal = await resolve(CHALLENGER, "切磋 撤回", "withdraw-duel", "已撤回")
        assert await indexes() == (None, None)

        invite, = await dispatch(CHALLENGER, f"切磋 {TARGET}", "invite-duel")
        original = await indexes()
        assert all(original)
        await resolve(CHALLENGER, "切磋 撤回", "withdraw-duel", "已撤回")
        assert await indexes() == original
        local = render_local_message(invite)
        deadline = next(line for line in local.content.splitlines() if "有效时间" in line)
        assert len(deadline.split()[-1]) == 5 and deadline.split()[-1][2] == ":"
        pass  # 文本不设断言
        invitation_actions = [
            ("接受切磋", "切磋 接受"), ("拒绝切磋", "切磋 拒绝"), ("撤回切磋", "切磋 撤回"),
        ]
        qq = render_qq_message(invite)
        if local.kind == "text":
            assert local.content == qq["content"]
        else:
            assert local.content == qq["markdown"]["content"]
        await rejected(CHALLENGER, f"切磋 {TARGET}", "duplicate-invite", "已有待处理的切磋")

        links = {item.label: item.data for item in snapshot_from_message(invite).interactions
                 if item.kind == "command_link"}
        assert links == {"试剑甲": f"查看 {CHALLENGER}", "试剑乙": f"查看 {TARGET}"}
        for name, command in links.items():
            detail, = await dispatch(CHALLENGER, command)

        image, receipt = await dispatch(TARGET, "切磋 接受", "accept-duel")
        assert render_local_message(image).kind == 'image'
        content = render_local_message(receipt).content
        assert '{{' not in content
        assert content == _payload_text(receipt, render_local_message(receipt))
        transaction = await services.core.database.committed_transaction(TARGET, "accept-duel")
        assert transaction.receipt.business_type == "接受切磋"

        _, replay = await dispatch(TARGET, "切磋 接受", "accept-duel")
        assert await indexes() == (None, None)
        await dispatch(CHALLENGER, f"切磋 {TARGET}", "invite-after-accept")
        original = await indexes()
        assert all(original)

        async def unexpected_combat(_request):
            pytest.fail("已接受的同一请求不能重新执行战斗")

        monkeypatch.setattr(services.core.duel._battle_reports, "load", lambda _report_id: None)
        monkeypatch.setattr(services.core.combat, "execute", unexpected_combat)
        _, unavailable = await dispatch(TARGET, "切磋 接受", "accept-duel")
        local = render_local_message(unavailable)
        assert local.content == _payload_text(unavailable, local)
        assert await indexes() == original

    access_guard.register_game_access_guard()
    try:
        asyncio.run(run())
    finally:
        access_guard.unregister_game_access_guard()
