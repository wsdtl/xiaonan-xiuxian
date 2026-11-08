"""判据 角色-115｜寿元

域：角色
规则来源：年龄按修行日数累计；寿元将尽只标记，不死亡、不禁行动
判什么：年龄到上限后 lifespan_full 为真，年龄钳在上限，血脉失效，但人物仍可读取。
不判什么：不判死亡/删档。
覆盖：见 COVERS。
反例：年龄超过上限仍显示为正常年龄，或寿元将尽被当成死亡。
"""

import asyncio
import uuid

from game.core.character.contracts import CharacterCreateCommand
from game.core.database import StateAddress, StateMutation, TransactionCommand

COVERS = ("game/core/character/", "文档/设计/角色与成长.md")
ALWAYS = False


def test_lifespan_full_marks_but_does_not_block(services) -> None:
    services_ = services
    suffix = uuid.uuid4().hex
    game_user_id = f"lifespan-{suffix }"
    asyncio.run(
        services_.core.character.create(
            CharacterCreateCommand(
                game_user_id, f"create-{suffix }", "寿元测试", "男", (15, 17), "人族"
            )
        )
    )
    profile = asyncio.run(services_.core.character.profile(game_user_id))
    limit = profile.lifespan + 100
    address = StateAddress(game_user_id, "character", "main")
    snapshot = asyncio.run(services_.core.database.get(address))
    assert snapshot is not None
    value = dict(snapshot.value)
    value["修行日数"] = limit
    asyncio.run(
        services_.core.database.commit(
            TransactionCommand(
                game_user_id,
                f"age-{suffix }",
                "测试寿元",
                (
                    StateMutation(
                        game_user_id, "character", "main", value, snapshot.version
                    ),
                ),
                {},
            )
        )
    )
    aged = asyncio.run(services_.core.character.profile(game_user_id))
    assert aged.lifespan_full
    assert aged.age == aged.lifespan
    combatant = asyncio.run(services_.core.character.combatant(game_user_id))
    assert combatant.bloodline_disabled
