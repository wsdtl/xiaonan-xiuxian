"""判据 迁移-007｜宗门炼制

域：玩法/宗门
规则来源：当前代码行为与该领域测试
判什么：宗门炼制用个人灵石，成品入万珍殿，贡献按实付÷200。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：宗门炼制规则被违反，但当前检查未报错。
"""

from __future__ import annotations

import asyncio

from types import SimpleNamespace

from game.core.asset import AssetEntry
from game.core.character.contracts import CharacterCreateCommand
from game.core.database.contracts import TransactionCommand
from game.core.sect_assets import SectProductGain


def _create(services, uid: str, name: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(uid, f"创建:{uid}", name, "男", (15, 17), "")
        )
    )


def _give_stones(services, uid: str, amount: int) -> None:
    plan = asyncio.run(
        services.core.character.plan_spirit_stone_change(uid, delta=amount)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(uid, f"灵石:{uid}", "测试种子", plan.operations, {})
        )
    )


def test_craft_uses_personal_stones_and_adds_contribution(services) -> None:
    uid = "P:炼制甲"
    _create(services, uid, "炼制甲宗")
    sect = asyncio.run(services.core.sect.create(uid, "建宗", "炼制甲宗", (15, 17)))
    asyncio.run(services.features.jiezhi.enter(uid, "进宗"))
    _give_stones(services, uid, 10_000)
    before = asyncio.run(services.core.asset.spirit_stone_balance(uid))

    materials = (
        AssetEntry(
            "基础物品",
            "兽宝",
            "200001",
            "",
            "测试兽宝",
            "01",
            "黄品",
            10,
        ),
    )
    plan = asyncio.run(
        services.core.sect_assets.plan_craft(
            uid,
            sect.sect_id,
            1_000,
            materials,
            SectProductGain("丹药", "100001", "01"),
        )
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(uid, "炼制:甲", "宗门炼丹", plan.operations, {})
        )
    )

    value = services.core.sect_assets
    balance = asyncio.run(services.core.asset.spirit_stone_balance(uid))
    assert balance == before - 1_000
    contribution = asyncio.run(services.core.character.contributions((uid,)))
    assert contribution[0][1] == plan.contribution
    assert plan.contribution == (value.material_value(materials) + 1_000) // 200
    assert value.material_value(
        (SimpleNamespace(item_id="200001", grade_id="01", quantity=10),)
    ) == value.material_value(materials)
    vault = asyncio.run(value.wanzhen(uid))
    assert vault.entries
    assert vault.entries[0].category == "丹药"
    page = asyncio.run(services.features.zongmen_sheshi.page("炼器", uid))
    assert page.facility.facility_type == "炼器"
    assert page.spirit_stones > 0

COVERS = (
    "game/core/asset/",
    "game/core/character/",
    "game/core/database/",
    "game/core/sect_assets/",
)
ALWAYS = False
