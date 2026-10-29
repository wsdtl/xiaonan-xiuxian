"""人物面板：资源覆盖与单一自动用药入口。"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.features.weizhi import CompanionView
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
        assert f"{name}:" in text, name
    assert "神魂上限" not in text
    assert "血气上限" not in text
    assert "精神上限" not in text
    assert text.count("自动用药") == 1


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
