"""判据 迁移-012｜传位回放

域：玩法/血脉
规则来源：当前代码行为与该领域测试
判什么：传位重试回放原回执，不按新壳重算。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：传位回放规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

from game.core.character.contracts import CharacterCreateCommand
from game.core.database.contracts import TransactionCommand


def test_succession_retry_replays_original_generation(services) -> None:
    user_id = "xuemai-replay"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-xuemai-replay", "旧壳", "男", (0, 0), ""
            )
        )
    )
    genealogy = {
        "代次": 0,
        "族谱": [
            {
                "编号": "C1",
                "族谱名": "新壳",
                "玩家名": "新壳",
                "性别": "女",
                "代次": 0,
                "父编号": "",
                "母编号": "",
                "DNA": "000000000000",
                "已传位": False,
            }
        ],
        "胎次": 0,
        "当前壳": user_id,
    }
    plan = services.core.bloodline.genealogy_mutation(user_id, genealogy, 0)
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(user_id, "seed-xuemai", "测试置备", (plan,), {})
        )
    )
    feature = services.features.xuemai
    first = asyncio.run(feature.succession(user_id, "C1"))
    second = asyncio.run(feature.succession(user_id, "C1"))
    assert first.generation == 1
    assert second.generation == 1
    assert second.new_code == first.new_code == "C1"
    assert second.new_name == first.new_name == "新壳"

COVERS = (
    "game/core/character/",
    "game/core/database/",
)
ALWAYS = False
