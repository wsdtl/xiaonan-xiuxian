"""判据 迁移-023｜人物面板

域：角色
规则来源：当前代码行为与该领域测试
判什么：人物面板资源覆盖与单一自动用药入口。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：人物面板规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.features.weizhi import CompanionView
import game.app as game_app
import game.cmd.查看与工具.查看 as view_command
from game.cmd.查看与工具.角色 import reply as character_reply
from game.cmd.查看与工具.查看 import reply
from message.renderers.plain_text import render_plain_text


def test_every_profile_resource_has_a_row(services) -> None:
    user = "character-panel-user"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user, "create-character-panel", "面板", "男", (15, 17), "")
        )
    )
    result = asyncio.run(services.features.chakan_juese.inspect(user))
    message = character_reply.overview(result, result.altitude_unit)
    text = render_plain_text(message.document)

    for name, _value in result.character.resources:
        if name == "护盾":
            continue
        assert f"{name}:" in text, name
    assert "护盾:" not in text
    assert "神魂上限" not in text
    assert "血气上限" not in text
    assert "精神上限" not in text
    assert text.count("自动用药") == 1


def test_view_static_companion_without_access_does_not_name_error(
    services, monkeypatch
) -> None:
    """道侣不在身边时，静态资料页也要能出来，不能抛 NameError。"""

    user = "view-static-companion"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user, "create-view-static", "查看测试", "男", (15, 17), "")
        )
    )
    captured = []

    async def fake_send(message, **kwargs):
        captured.append(message)

    monkeypatch.setattr(view_command, "send_game_reply", fake_send)
    monkeypatch.setattr(game_app, "_services", services)
    asyncio.run(view_command.inspect_entity(user, "500001", None))
    assert captured, "静态道侣页没有发出任何消息"


def test_companion_panel_uses_character_sections() -> None:
    view = CompanionView(
        companion_id="500001",
        name="青璃",
        realm_name="灵动",
        level=3,
        experience=20,
        attributes={"血气上限": 100, "攻击": 10},
        resources={"血气": 100},
        weapon_name="青锋",
        weapon_level=2,
    )
    message = reply.companion(
        type("Copy", (), {"cultivator_icon": "game.role"})(),
        view,
        (),
    )
    text = render_plain_text(message.document)
    assert "身份" in text
    assert "资源" in text
    assert "属性" in text
    assert "本命武器" in text

COVERS = (
    "game/app.py",
    "game/cmd/",
    "game/core/character/",
    "game/features/weizhi/",
    "message/",
)
ALWAYS = False
