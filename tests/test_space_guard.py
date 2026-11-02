"""宗门建筑命令在空间外自动进入空间。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import game.app as app_module
from game.core.character.contracts import CharacterCreateCommand
from game.cmd.space_guard import _space_guard
from launch.adapter.command_guard import CommandGuardContext


def test_sect_command_guard_auto_enters(services) -> None:
    user_id = "P:守卫甲"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "创建:守卫甲", "守卫甲", "男", (21, 22), "")
        )
    )
    asyncio.run(services.features.zongmen.create(user_id, "建:守卫甲", "守卫宗"))
    old = app_module._services
    app_module._services = services
    try:
        context = CommandGuardContext(
            message_context=SimpleNamespace(
                user_id=user_id,
                request_id="guard",
                command="藏经阁",
                message="",
            ),
            command_metadata={"space": "宗门"},
        )
        decision = asyncio.run(_space_guard(context))
    finally:
        app_module._services = old
    assert not decision.blocked
    location = asyncio.run(services.core.location.current(user_id))
    assert location.space_type == "芥子空间"
    assert location.space_id == "守卫宗"
