"""判据 命令-102｜武器操作

域：命令
规则来源：装备武器/赠送武器命令必须真正改动双方状态
判什么：直接调用命令处理器，切换后当前装备变化，转赠后武器进目标实例表。
不判什么：不判消息排版。
覆盖：见 COVERS。
反例：命令只注册、不提交状态，或转赠只改发送方。
"""

import asyncio
from types import SimpleNamespace

import game.app
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand

COVERS = ("game/cmd/",)
ALWAYS = False


def _create(services, game_user_id: str, name: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, f"create-{game_user_id }", name, "男", (15, 17), ""
            )
        )
    )


def test_weapon_commands_change_state(services, monkeypatch) -> None:
    _create(services, "cmd-weapon-a", "命令甲")
    _create(services, "cmd-weapon-b", "命令乙")
    uids, mutation, _ = asyncio.run(
        services.core.character.plan_weapon_batch(
            "cmd-weapon-a", (("710001", "凡器", 1),)
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("cmd-weapon-a", "cmd-buy", "测试武器", (mutation,), {})
        )
    )
    uid = uids[0]
    from importlib import import_module

    character_commands = import_module("game.cmd.修行.人物培养")
    from game.cmd.command import registered_commands

    calls = []

    async def fake(message, **kwargs):
        calls.append((message, kwargs))

    monkeypatch.setattr(character_commands, "send_game_reply", fake)
    monkeypatch.setattr(game.app, "_services", services)
    context = SimpleNamespace(request_id="cmd-equip")
    asyncio.run(character_commands.equip_weapon("cmd-weapon-a", uid, context, None))
    profile = asyncio.run(services.core.character.profile("cmd-weapon-a"))
    assert profile.weapon.uid == uid
    assert len(calls) == 1

    calls.clear()
    context = SimpleNamespace(request_id="cmd-gift")
    asyncio.run(
        character_commands.gift_weapon("cmd-weapon-a", f"命令乙 {uid}", context, None)
    )
    target = asyncio.run(services.core.character.profile("cmd-weapon-b"))
    assert uid in {value.uid for value in target.weapons}
    assert len(calls) == 1
    assert "赠送武器" in {row[0] for row in registered_commands()}

    # 相同平台请求重发：武器已转出，仍应回放成功而非查源武器库报不存在。
    before = asyncio.run(services.core.database.list_for_user("cmd-weapon-b"))
    asyncio.run(character_commands.gift_weapon("cmd-weapon-a", f"命令乙 {uid}", context, None))
    from message.renderers.plain_text import render_plain_text
    assert "已转赠" in render_plain_text(calls[-1][0].build().document)
    assert asyncio.run(services.core.database.list_for_user("cmd-weapon-b")) == before
