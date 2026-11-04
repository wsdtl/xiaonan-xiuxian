"""判据 迁移-028｜道侣神魂

域：角色
规则来源：当前代码行为与该领域测试
判什么：道侣神魂是当前存档的必填资源，不再为旧存档兜底。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：道侣神魂规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.companion import CompanionStateError
from game.core.companion.service import _instance_value
from game.core.database.contracts import StateMutation, TransactionCommand


def _seed_instance(services, user_id: str, value: dict) -> None:
    async def seed() -> None:
        await services.core.database.commit(
            TransactionCommand(
                user_id,
                "seed-companion-soul",
                "测试置备",
                (
                    StateMutation(
                        user_id,
                        "companion_relation",
                        "500001",
                        {
                            "当前好感": "100",
                            "赠礼累计": {},
                            "首次圆满时间": "",
                            "首次邀约时间": "2026-10-29T00:00:00+00:00",
                        },
                        0,
                    ),
                    StateMutation(
                        user_id,
                        "companion_active",
                        "main",
                        {"道侣编号": "500001"},
                        0,
                    ),
                    StateMutation(
                        user_id,
                        "companion_instance",
                        "500001",
                        value,
                        0,
                    ),
                ),
                {},
            )
        )

    asyncio.run(seed())


def test_new_companion_instance_has_soul(services) -> None:
    user_id = "companion-soul-new"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-companion-soul", "神魂测试", "男", (15, 17), ""
            )
        )
    )
    companion = services.core.companion
    instance = companion._new_instance(companion.definition("500001"), None)
    assert instance.attributes["神魂上限"] > 0
    assert instance.resources["神魂"] > 0
    _seed_instance(services, user_id, _instance_value(instance, services.core.forging))
    spec = asyncio.run(companion.combatant(user_id))
    assert spec is not None and spec.soul > 0


def test_old_companion_instance_without_soul_is_rejected(services) -> None:
    user_id = "companion-soul-old"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-companion-old", "旧存档", "男", (15, 17), ""
            )
        )
    )
    companion = services.core.companion
    instance = companion._new_instance(companion.definition("500001"), None)
    value = _instance_value(instance, services.core.forging)
    value["属性"] = dict(value["属性"])
    value["属性"]["神魂上限"] = 0
    value["资源"] = dict(value["资源"])
    value["资源"].pop("神魂", None)
    _seed_instance(services, user_id, value)

    with pytest.raises(CompanionStateError):
        asyncio.run(companion.instance(user_id, "500001"))



def test_companion_retreat_settlement_keeps_soul(services) -> None:
    user_id = "companion-soul-retreat"
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                user_id, "create-companion-retreat", "神魂闭关", "男", (15, 17), ""
            )
        )
    )
    companion = services.core.companion
    instance = companion._new_instance(companion.definition("500001"), None)
    _seed_instance(services, user_id, _instance_value(instance, services.core.forging))

    started = asyncio.run(
        services.features.biguan.start(user_id, "start-companion-soul")
    )
    settlement = asyncio.run(
        services.features.biguan.settle(
            user_id,
            "settle-companion-soul",
            now=started.maximum_ends_at + timedelta(seconds=1),
        )
    )
    row = next(
        character
        for character in settlement.users[0].characters
        if character.companion
    )
    assert row.soul is not None and row.soul > 0
    assert row.soul_max > 0

COVERS = (
    "game/core/character/",
    "game/core/companion/",
    "game/core/database/",
)
ALWAYS = False
