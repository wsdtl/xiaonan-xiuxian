"""判据 角色-106｜整套装配

域：角色
规则来源：玩家可以从道藏取 6 功法 + 6 真意整套装配
判什么：真实取得卡牌所有权后，整套装配能提交并进入战斗快照。
不判什么：不判具体战斗强度。
覆盖：见 COVERS。
反例：装配只改槽位不走所有权，或战斗快照漏卡。
"""

import asyncio
from dataclasses import replace

import pytest

from game.core.asset import CultivationAcquisition
from game.core.character.contracts import CharacterCreateCommand
from game.core.database import TransactionCommand

COVERS = ("game/core/character/", "game/core/asset/")
ALWAYS = False


def test_full_build_assembly(services, data_service) -> None:
    game_user_id = "assembly-full"
    build = data_service.entity("构筑", "600001")
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, "create-asm", "装配甲", "男", (15, 17), ""
            )
        )
    )
    acquisitions = tuple(
        CultivationAcquisition(category, content_id, "01")
        for category in ("功法", "真意")
        for content_id in build[category]
    )
    plan = asyncio.run(
        services.core.asset.plan_cultivation_acquisitions(game_user_id, acquisitions)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(game_user_id, "own-asm", "测试取得", plan.operations, {})
        )
    )
    slots = {
        category: [{"编号": content_id, "品级": "01"} for content_id in build[category]]
        for category in ("功法", "真意")
    }
    assembly = asyncio.run(
        services.core.character.plan_assembly(game_user_id, {**slots, "器律": []})
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                game_user_id, "assemble-asm", "测试装配", assembly.operations, {}
            )
        )
    )
    profile = asyncio.run(services.core.character.profile(game_user_id))
    assert len(profile.equipped_content) == 12
    spec = asyncio.run(services.core.character.combatant(game_user_id))
    assert len(spec.build) == 12
    snapshot = asyncio.run(services.core.asset.snapshot(game_user_id))
    intents = tuple(
        entry
        for entry in snapshot.entries
        if entry.category == "道藏" and entry.subcategory == "真意"
    )
    assert len(intents) == 6


def test_fixed_bonus_uses_owned_grade_once(services):
    core = services.core
    for grade, multiplier in (("01", 1), ("05", 2)):
        uid = "fixed-grade-" + grade
        asyncio.run(core.character.create(CharacterCreateCommand(
            uid, "create-" + uid, "品级常驻核对" + grade, "男", (15, 17), "")))
        before = asyncio.run(core.character.combatant(uid))
        acquisition = asyncio.run(core.asset.plan_cultivation_acquisitions(uid, (
            CultivationAcquisition("功法", "400103", grade),)))
        asyncio.run(core.database.commit(TransactionCommand(uid, "own-" + uid, "测试取得", acquisition.operations, {})))
        assembly = asyncio.run(core.character.plan_assembly(uid, {
            "功法": [{"编号": "400103", "品级": grade}], "真意": [], "器律": [],
        }))
        asyncio.run(core.database.commit(TransactionCommand(uid, "equip-" + uid, "测试装配", assembly.operations, {})))
        after = asyncio.run(core.character.combatant(uid))
        assert after.attributes["精神上限"] - before.attributes["精神上限"] == pytest.approx(10 * multiplier)
        assert after.growth_base["精神上限"] - before.growth_base.get("精神上限", 0) == pytest.approx(10 * multiplier)
        assert next(ref for ref in after.build if ref.content_id == "400103").power_multiplier == multiplier
        fighter = core.combat._require_engine()._build_fighter(core.combat._runtime_snapshot(replace(after, dna="", momentum=None)))
        assert fighter.attributes["精神上限"] == after.attributes["精神上限"]
