"""判据 迁移-039｜闭关神魂

域：行动
规则来源：当前代码行为与该领域测试
判什么：闭关恢复神魂，伤势拆成可查看的一行一个。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：闭关神魂规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio
from datetime import datetime

from game.cmd.行动.闭关 import reply
from game.core.character.contracts import CharacterCreateCommand
from game.core.database.contracts import StateAddress, StateMutation, TransactionCommand
from game.core.growth.contracts import UnitResources
from game.core.retreat import (
    RetreatCharacterSummary,
    RetreatSettlement,
    RetreatUserSummary,
)
from message.renderers.plain_text import render_plain_text


def test_retreat_restores_soul(services) -> None:
    user_id = "retreat-soul-e2e"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(user_id, "create-retreat-soul", "闭关神魂", "男", (0, 0), "")
        )
    )

    async def lower_soul() -> None:
        snapshot = await services.core.database.get(
            StateAddress(user_id, "character", "main")
        )
        assert snapshot is not None
        value = dict(snapshot.value)
        resources = dict(value["资源"])
        resources["神魂"] = 10
        value["资源"] = resources
        await services.core.database.commit(
            TransactionCommand(
                user_id,
                "lower-retreat-soul",
                "测试",
                (
                    StateMutation(
                        user_id, "character", "main", value, snapshot.version
                    ),
                ),
                {},
            )
        )

    asyncio.run(lower_soul())
    plan = asyncio.run(
        services.core.character.plan_retreat_settlement(
            user_id,
            experience=0,
            health_recovery_ratio=0,
            spirit_recovery_ratio=0,
            soul_recovery_ratio=0.2,
        )
    )
    assert plan.resources.soul == 30


def test_retreat_summary_splits_and_links_injuries(services) -> None:
    copy = services.features.biguan.copy()
    value = RetreatSettlement(
        "retreat-summary",
        "青州",
        1,
        6,
        1,
        (
            RetreatUserSummary(
                "retreat-summary-user",
                "甲",
                (
                    RetreatCharacterSummary(
                        "甲",
                        False,
                        1,
                        1,
                        1,
                        UnitResources(
                            health=80,
                            spirit=70,
                            soul=30,
                            health_max=100,
                            spirit_max=100,
                            soul_max=100,
                        ),
                        (("裂伤", 1, 0),),
                        (("淤伤", 2),),
                    ),
                ),
                (),
            ),
        ),
        datetime.now(),
        False,
    )
    message = reply.settlement_summary(copy, services.features.biguan, value)
    text = render_plain_text(message.document)
    assert "神魂" in text
    assert "裂伤" in text
    assert "淤伤" in text
    assert "裂伤、淤伤" not in text

COVERS = (
    "game/cmd/",
    "game/core/character/",
    "game/core/database/",
    "game/core/growth/",
    "game/core/retreat/",
    "message/",
)
ALWAYS = False
