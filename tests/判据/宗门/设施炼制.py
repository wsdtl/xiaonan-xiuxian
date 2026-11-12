"""判据 宗门-103｜设施炼制

域：宗门 / 炼制设施
规则来源：丹鼎阁消耗个人材料与灵石，产出进万珍殿并记个人贡献（data/玩法/宗门/丹鼎阁、宗门/宗门事务.贡献）
判什么：预览列出材料与灵石；炼制扣材料、扣灵石、产出入万珍殿、贡献入账；同请求重放不再扣一份；材料不足直接拒绝。
不判什么：不判炼器/炼阵分支，不判贡献换算比例与价格。
覆盖：game/core/sect_facilities/、game/core/sect_assets/、data/玩法/宗门/丹鼎阁/
反例：炼制后材料还在，或重放又扣一次灵石。
"""
import asyncio
import uuid

import pytest

from game.core.asset import InventoryAdjustment
from game.core.database import TransactionCommand
from game.core.location import SpaceChangeCommand
from game.core.sect_facilities import SectFacilityError

COVERS = (
    "game/core/sect_facilities/",
    "game/core/sect_assets/",
    "data/玩法/宗门/丹鼎阁/",
)
ALWAYS = False
RECIPE = "100001"
GRADE = "01"
MATERIALS = (
    ("200001", GRADE),
    ("220032", GRADE),
    ("210001", GRADE),
)
STONES = 10000


def _user() -> str:
    return uuid.uuid4().hex


async def _sect_member(services) -> tuple[str, str]:
    user = _user()
    await services.features.chuangjian_renwu.create_from_text(
        user, f"create-{user}", "男", default_name="炼者" + user[:4]
    )
    snapshot = await services.core.sect.create(
        user, f"sect-{user}", "百炼宗" + user[:4], (0, 0)
    )
    await services.core.location.change_space(
        SpaceChangeCommand(user, f"space-{user}", (user,), "芥子空间", snapshot.space_id)
    )
    return user, snapshot.sect_id


async def _grant(services, user: str, adjustments, request: str) -> None:
    plan = await services.core.asset.plan_inventory_changes(user, tuple(adjustments))
    await services.core.database.commit(
        TransactionCommand(user, request, "测试发放", plan.operations, {})
    )


async def _craft_flow(services) -> None:
    user, sect_id = await _sect_member(services)
    asset = services.core.asset
    facilities = services.core.sect_facilities

    stones = await asset.plan_spirit_stone_change(user, STONES)
    await services.core.database.commit(
        TransactionCommand(user, f"stones-{user}", "测试灵石", stones.operations, {})
    )
    await _grant(
        services,
        user,
        [InventoryAdjustment(item_id, grade, 1) for item_id, grade in MATERIALS],
        f"materials-{user}",
    )
    stones_before = await asset.spirit_stone_balance(user)

    preview = await facilities.preview_alchemy(user, RECIPE)
    assert preview.assessment.can_refine
    assert preview.spirit_stone_cost > 0
    required = {(item.item_id, item.grade_id) for item in preview.assessment.materials}
    assert required == set(MATERIALS)

    result = await facilities.refine(user, f"refine-{user}", RECIPE)
    assert result.replayed is False
    assert result.product_id == RECIPE
    assert result.grade_or_stage == "黄品"
    assert result.spirit_stone_cost == preview.spirit_stone_cost
    assert result.contribution > 0
    assert await asset.spirit_stone_balance(user) == (
        stones_before - result.spirit_stone_cost
    )
    for item_id, _grade in MATERIALS:
        assert await asset.inventory_stacks(user, item_id) == ()

    vault = await services.core.sect_assets.wanzhen(user)
    entry = next(value for value in vault.entries if value.content_id == RECIPE)
    assert entry.quantity == 1
    progress = await services.core.sect_progress.snapshot(sect_id)
    assert progress.total_contribution == result.contribution

    replay = await facilities.refine(user, f"refine-{user}", RECIPE)
    assert replay.replayed is True
    assert await asset.spirit_stone_balance(user) == (
        stones_before - result.spirit_stone_cost
    )


def test_craft_consumes_materials_and_records_contribution(services) -> None:
    asyncio.run(_craft_flow(services))


async def _missing_materials(services) -> None:
    user, _sect_id = await _sect_member(services)
    asset = services.core.asset
    facilities = services.core.sect_facilities
    stones = await asset.plan_spirit_stone_change(user, STONES)
    await services.core.database.commit(
        TransactionCommand(user, f"stones-{user}", "测试灵石", stones.operations, {})
    )
    stones_before = await asset.spirit_stone_balance(user)

    preview = await facilities.preview_alchemy(user, RECIPE)
    assert not preview.assessment.can_refine
    with pytest.raises(SectFacilityError):
        await facilities.refine(user, f"refine-{user}", RECIPE)
    assert await asset.spirit_stone_balance(user) == stones_before


def test_craft_without_materials_is_rejected(services) -> None:
    asyncio.run(_missing_materials(services))
