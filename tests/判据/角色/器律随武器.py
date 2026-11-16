"""判据 角色-107｜器律随武器

域：角色
规则来源：器律绑定武器实例，武器整把转赠时器律一起走
判什么：给武器覆炼器律后转赠，目标拿到同一把 uid 且器律仍在。
不判什么：不判器律数值强度。
覆盖：见 COVERS。
反例：转赠只移动武器等级，器律留在发送方或丢失。
"""

import asyncio
import pytest

from game.core.character.contracts import CharacterCreateCommand
from game.core.character.contracts import CharacterStateError
from game.core.database import StateAddress, TransactionCommand

COVERS = ("game/core/character/", "game/core/forging/", "data/物品/内容/器律/")
ALWAYS = False


def test_loaded_law_cannot_exceed_weapon_stage(services, data_service):
    core = services.core
    uid = "law-read-boundary"
    _create(services, uid, "器律读取边界")
    state = asyncio.run(core.database.get(StateAddress(uid, "weapon", "main")))
    # 同时保留一个开放孔，确保拒绝原因是器阶而非孔数。
    value = {"装备": state.value["装备"], "实例": {
        key: dict(raw) for key, raw in state.value["实例"].items()}}
    weapon = value["实例"][value["装备"]]
    stage = next(stage for stage in core.forging.stages() if stage.open_law_slots)
    weapon["器阶"] = stage.name
    weapon["器律"] = [next(cid for cid, row in data_service.entities("器律").items()
        if not core.forging.law_allowed_stage(stage.name, row["器阶"]))]
    with pytest.raises(CharacterStateError, match="高于当前器阶"):
        core.character._weapon_profile(value)


def _create(services, game_user_id: str, name: str) -> None:
    asyncio.run(
        services.core.character.create(
            CharacterCreateCommand(
                game_user_id, f"create-{game_user_id }", name, "男", (15, 17), ""
            )
        )
    )


def test_law_travels_with_weapon(services, data_service) -> None:
    _create(services, "law-a", "器律甲")
    _create(services, "law-b", "器律乙")
    law = next(iter(data_service.entities("器律").values()))
    law_id = str(law["编号"])
    stage = str(law["器阶"])
    uids, mutation, _ = asyncio.run(
        services.core.character.plan_weapon_batch("law-a", (("710001", stage, 1),))
    )
    uid = uids[0]
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("law-a", "buy-law", "测试武器", (mutation,), {})
        )
    )
    equip = asyncio.run(
        services.core.character.plan_weapon_equip("law-a", weapon_uid=uid)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("law-a", "equip-law", "测试装备", (equip,), {})
        )
    )
    law_plan = asyncio.run(
        services.core.character.plan_weapon_law("law-a", law_id=law_id, slot=1)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand(
                "law-a", "law-law", "测试器律", (law_plan.operation,), {}
            )
        )
    )
    before = asyncio.run(
        services.core.database.get(StateAddress("law-a", "weapon", "main"))
    ).value
    assert before["实例"][uid]["器律"] == (law_id,)
    left, right = asyncio.run(
        services.core.character.plan_weapon_transfer("law-a", "law-b", weapon_uid=uid)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("law-a", "gift-law", "测试转赠", (left, right), {})
        )
    )
    target = asyncio.run(
        services.core.database.get(StateAddress("law-b", "weapon", "main"))
    ).value
    assert target["实例"][uid]["器律"] == (law_id,)
    equip_target = asyncio.run(
        services.core.character.plan_weapon_equip("law-b", weapon_uid=uid)
    )
    asyncio.run(
        services.core.database.commit(
            TransactionCommand("law-b", "equip-target", "测试装备", (equip_target,), {})
        )
    )
    spec = asyncio.run(services.core.character.combatant("law-b"))
    assert any(ref.section == "器律" and ref.content_id == law_id for ref in spec.build)
