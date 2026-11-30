"""判据 战斗｜主动开战统一链路

域：战斗
规则来源：探险主动开战确认的通用链路 raw.image → 战斗 → display。
判什么：表情先发、表情失败不挡战斗、结果走主动展示页；战斗异常向外抛。
不判什么：切磋/宗门战的具体业务流程（各自判据覆盖）。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""

from __future__ import annotations

import asyncio

import pytest

from launch.adapter import ReplyTarget
from message import Header

from plugins.xiuxian.game.cmd import battle_flow

COVERS = (
    "plugins/xiuxian/game/cmd/battle_flow.py",
    "plugins/xiuxian/game/cmd/行动/探险/__init__.py",
)


def _target() -> ReplyTarget:
    return ReplyTarget("qq", "user", "group", "group")


def test_active_battle_sends_sticker_then_page(monkeypatch):
    calls = []

    async def fake_player(message, **kwargs):
        calls.append(("image", str(message.image)))

    async def fake_header(user):
        return Header(enabled=True, before="测试 炼气 Lv.1", code="1234", after="")

    async def fake_system(message, target, **kwargs):
        calls.append(("page", message, target, kwargs))

    monkeypatch.setattr(battle_flow, "send_player_message", fake_player)
    monkeypatch.setattr(battle_flow, "player_header", fake_header)
    monkeypatch.setattr(battle_flow, "send_system_message", fake_system)

    async def action():
        calls.append(("battle",))
        return "settled"

    def page(result):
        assert result == "settled"
        return {"原因": "失败"}

    result = asyncio.run(
        battle_flow.run_active_battle(
            sticker="static/images/active/探险.png",
            game_user_id="user",
            exit_key="探险-失败",
            action=action,
            page=page,
            request_id="req",
            target=_target(),
        )
    )

    assert result == "settled"
    assert [item[0] for item in calls] == ["image", "battle", "page"]
    assert calls[2][3]["proactive"] is False
    pass  # 文本不设断言
    page_message = calls[2][1]
    page_text = page_message.content if hasattr(page_message, "content") else page_message.markdown
    assert "1234" not in page_text


def test_active_battle_sticker_failure_does_not_block_battle(monkeypatch):
    async def fail_player(*args, **kwargs):
        raise RuntimeError("image failed")

    async def fake_header(user):
        return Header(enabled=True, before="测试", code="", after="")

    async def fake_system(*args, **kwargs):
        return True

    monkeypatch.setattr(battle_flow, "send_player_message", fail_player)
    monkeypatch.setattr(battle_flow, "player_header", fake_header)
    monkeypatch.setattr(battle_flow, "send_system_message", fake_system)

    async def action():
        return "ok"

    result = asyncio.run(
        battle_flow.run_active_battle(
            sticker="static/images/active/探险.png",
            game_user_id="user",
            exit_key="探险-失败",
            action=action,
            page=lambda value: {"原因": "失败"},
            request_id="req",
            target=_target(),
        )
    )
    assert result == "ok"


def test_active_battle_battle_error_propagates(monkeypatch):
    async def fake_player(*args, **kwargs):
        return True

    async def fake_header(user):
        return Header(enabled=True, before="测试", code="", after="")

    async def fake_system(*args, **kwargs):
        return True

    monkeypatch.setattr(battle_flow, "send_player_message", fake_player)
    monkeypatch.setattr(battle_flow, "player_header", fake_header)
    monkeypatch.setattr(battle_flow, "send_system_message", fake_system)

    async def action():
        raise ValueError("battle failed")

    with pytest.raises(ValueError):
        asyncio.run(
            battle_flow.run_active_battle(
                sticker="static/images/active/探险.png",
                game_user_id="user",
                    exit_key="探险-失败",
                action=action,
                page=lambda value: {},
                request_id="req",
                target=_target(),
            )
        )
