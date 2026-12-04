"""判据 宗门-112｜宗门战接受主动开战

域：宗门
规则来源：主动开战统一链路（2026-11-24）：宗门战接受走 raw.image → 战斗 → display。
判什么：
  1. 接受：先发宗门战占位表情，再执行 feature.accept，结果走
     send_system_message 主动展示页（标题「宗门战 接受」、出口「宗门战-回应」）。
  2. 约战/拒绝/撤回/查看：不发表情、不执行 accept，仍走原被动回包。
  3. 表情发送失败不挡接受与结果页。
  4. 接受抛 SectWarError 时仍走现有 error 回包，不推主动结果页。
不判什么：QQ 真实送达、宗门战结算与战报、文案排版。
覆盖：COVERS 仅声明本文件实际执行的路径。
反例：约战也甩表情；接受不推主动页；表情失败阻断开战。
"""

from __future__ import annotations

import asyncio
import pathlib
from types import SimpleNamespace

import pytest

import plugins.xiuxian.game.app as game_app
import message.gateway as gateway
from plugins.xiuxian.game.cmd import message_dispatch
from plugins.xiuxian.game.cmd.宗门 import 宗门战
from plugins.xiuxian.game.features.zongmen_zhan import SectWarError
from launch.adapter import MessageContext, ReplyTarget
from launch.adapter.context import (
    reset_current_message_context,
    set_current_message_context,
)
from launch.paths import current_static_dir
from message import RawImage, RawText, RenderedTemplate

COVERS = (
    "plugins/xiuxian/game/cmd/宗门/宗门战/",
    "plugins/xiuxian/game/cmd/battle_flow.py",
    "plugins/xiuxian/game/cmd/message_dispatch.py",
    "plugins/xiuxian/game/cmd/system_dispatch.py",
    "plugins/xiuxian/static/images/active/宗门战.png",
)
ALWAYS = False

REQUEST_ID = "request-1"
IDENTITY = "测试 炼气 Lv.1"

_TEXT = {
    ("状态", "战斗中"): "战斗中",
    ("查看", "状态"): "状态",
    ("查看", "对阵"): "对阵",
    ("查看", "双方"): "双方",
    ("格式", "双方"): "{甲} 对 {乙}",
    ("查看", "参与用户"): "参与用户",
    ("查看", "同行道侣"): "同行道侣",
    ("查看", "剩余时间"): "剩余时间",
    ("查看", "胜负"): "胜负",
    ("查看", "战报"): "战报",
    ("查看", "打开战报"): "打开战报",
    ("结果", "平局"): "平局",
    ("错误", "标题"): "宗门战",
    ("错误", "失败"): "宗门战 失败",
    ("错误", "格式"): "写法见帮助按钮",
    ("错误", "约战写法"): "约战格式",
    ("错误", "约战命令"): "宗门战 对方宗门",
}


def _target() -> ReplyTarget:
    return ReplyTarget("local", "user-openid", "user-openid", "private")


def _context(target: ReplyTarget) -> MessageContext:
    return MessageContext(
        adapter="local",
        game_user_id="user",
        request_id=REQUEST_ID,
        command="宗门战",
        message="宗门战 接受",
        raw_message="宗门战 接受",
        conversation_type="private",
        reply_target=target,
    )


def _value() -> SimpleNamespace:
    return SimpleNamespace(
        status="战斗中",
        attacker_name="甲宗",
        defender_name="乙宗",
        attacker_count=1,
        defender_count=1,
        attacker_companion_count=0,
        defender_companion_count=0,
        ends_at=None,
        winner="",
        report_id="",
    )


class _Feature:
    """宗门战命令层真正调用到的玩法成员。"""

    def __init__(self, events: list[str], *, accept_error: BaseException | None = None):
        self._events = events
        self._accept_error = accept_error
        self.calls: list[tuple] = []

    async def accept(self, game_user_id: str, request_id: str):
        self._events.append("accept")
        self.calls.append(("accept", game_user_id, request_id))
        if self._accept_error is not None:
            raise self._accept_error
        return _value()

    async def reject(self, game_user_id: str, request_id: str):
        self.calls.append(("reject", game_user_id, request_id))
        return _value()

    async def withdraw(self, game_user_id: str, request_id: str):
        self.calls.append(("withdraw", game_user_id, request_id))
        return _value()

    async def challenge(self, game_user_id: str, target: str, request_id: str):
        self.calls.append(("challenge", game_user_id, target, request_id))
        return _value()

    async def current(self, game_user_id: str, request_id: str):
        self.calls.append(("current", game_user_id, request_id))
        return _value()

    def text(self, section: str, key: str, values=None) -> str:
        template = _TEXT.get((section, key), f"{section}.{key}")
        return template.format_map(values or {})

    def error(self, error: BaseException) -> str:
        return str(error)

    def actions(self, status: str) -> tuple:
        return ()


def _run(
    monkeypatch,
    raw: str,
    *,
    accept_error: BaseException | None = None,
    sticker_fails: bool = False,
):
    events: list[str] = []
    feature = _Feature(events, accept_error=accept_error)

    async def public_profile(_game_user_id: str):
        return SimpleNamespace(name="测试 炼气", level=1)

    services = SimpleNamespace(
        features=SimpleNamespace(
            zongmen_zhan=feature,
            chakan_juese=SimpleNamespace(public_profile=public_profile),
        )
    )
    player_sent: list[tuple[object, dict]] = []
    system_sent: list[tuple[object, dict]] = []

    async def player_send(message, **kwargs):
        events.append("image" if isinstance(message, RawImage) else "reply")
        player_sent.append((message, kwargs))
        if sticker_fails and isinstance(message, RawImage):
            raise RuntimeError("图片发送失败")
        return True

    async def system_send(message, **kwargs):
        events.append("page")
        system_sent.append((message, kwargs))
        return True

    monkeypatch.setattr(game_app, "current_game_services", lambda: services)
    monkeypatch.setattr(宗门战, "current_game_services", lambda: services)
    monkeypatch.setattr(message_dispatch, "send", player_send)
    monkeypatch.setattr(gateway, "_GATEWAY", {"current": SimpleNamespace(send_message=system_send)})

    target = _target()
    context = _context(target)

    async def invoke() -> None:
        token = set_current_message_context(context)
        try:
            await 宗门战.sect_war_root("user", raw, context)
        finally:
            reset_current_message_context(token)

    asyncio.run(invoke())
    return SimpleNamespace(
        events=events,
        feature=feature,
        target=target,
        player_sent=player_sent,
        system_sent=system_sent,
    )


def _page(sent: tuple[object, dict]) -> tuple[object, dict]:
    message, kwargs = sent
    assert isinstance(message, (RenderedTemplate, RawText))
    return message, kwargs


def test_accept_sends_sticker_then_accepts_and_pushes_proactive_page(monkeypatch):
    run = _run(monkeypatch, "接受")

    assert run.events == ["image", "accept", "page"]
    assert (current_static_dir() / 宗门战.STICKER.removeprefix("static/")).is_file()
    assert len(run.player_sent) == 1
    image, _ = run.player_sent[0]
    assert isinstance(image, RawImage)
    assert pathlib.Path(image.image) == current_static_dir() / 宗门战.STICKER.removeprefix("static/")
    assert run.feature.calls == [("accept", "user", REQUEST_ID)]

    assert len(run.system_sent) == 1
    message, kwargs = _page(run.system_sent[0])
    assert message.markdown.startswith(IDENTITY)
    assert kwargs["target"] is run.target
    assert kwargs["proactive"] is False
    assert kwargs["request_id"] == f"{REQUEST_ID}:开战"


def test_accept_sticker_failure_still_opens_battle(monkeypatch):
    run = _run(monkeypatch, "接受", sticker_fails=True)

    assert run.events == ["image", "accept", "page"]
    assert run.feature.calls == [("accept", "user", REQUEST_ID)]
    assert len(run.system_sent) == 1
    message, kwargs = _page(run.system_sent[0])
    assert kwargs["proactive"] is False


def test_accept_unknown_error_uses_generic_reply(monkeypatch):
    run = _run(monkeypatch, "接受", accept_error=SectWarError("busy"))

    assert run.events == ["image", "accept", "reply"]
    assert run.feature.calls == [("accept", "user", REQUEST_ID)]
    assert run.system_sent == []
    assert len(run.player_sent) == 2
    message, kwargs = _page(run.player_sent[1])
    assert "proactive" not in kwargs
    pass  # 文本不设断言
    text = message.markdown if hasattr(message, "markdown") else message.content
    assert "busy" not in text


@pytest.mark.parametrize(
    ("raw", "expected_call", "expected_exit"),
    [
        ("青云宗", ("challenge", "user", "青云宗", REQUEST_ID), "宗门战-约战"),
        ("拒绝", ("reject", "user", REQUEST_ID), "宗门战-回应"),
        ("撤回", ("withdraw", "user", REQUEST_ID), "宗门战-回应"),
        ("", ("current", "user", REQUEST_ID), "宗门战-状态"),
    ],
)
def test_other_branches_do_not_send_sticker_or_start_battle(
    monkeypatch, raw, expected_call, expected_exit
):
    run = _run(monkeypatch, raw)

    assert run.events == ["reply"]
    assert run.feature.calls == [expected_call]
    assert all(not isinstance(message, RawImage) for message, _ in run.player_sent)
    assert run.system_sent == []

    message, kwargs = _page(run.player_sent[0])
    assert "proactive" not in kwargs
