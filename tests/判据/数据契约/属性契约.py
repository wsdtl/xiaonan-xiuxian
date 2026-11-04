"""判据 数据契约-014｜属性契约

域：数据契约
规则来源：data/基础 的属性定义、属性块与长期伤势
判什么：基础属性血气/神魂必须成对同值；发展效果允许单轴，双写必须同值；长期伤势每一条血量伤害必须有神魂伤害同构。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：血气/神魂不成对，或伤势只写血气伤害不写神魂同构。
"""
import asyncio
from datetime import timedelta

import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.companion import CompanionStateError
from game.core.companion.service import _instance_value
from game.core.database.contracts import StateMutation, TransactionCommand

from tests.支持.审查.数据驱动 import (
    check_injury_soul_damage,
    check_life_attribute_pairs,
)

COVERS = (
    "data/",
    "game/core/character/",
    "game/core/companion/",
    "game/core/database/",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def test_life_attribute_pairs() -> None:
    failures = check_life_attribute_pairs()
    assert not failures, _render_failures(failures)


def test_injury_soul_damage() -> None:
    failures = check_injury_soul_damage()
    assert not failures, _render_failures(failures)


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
