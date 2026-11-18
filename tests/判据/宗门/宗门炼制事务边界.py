"""判据 宗门-108｜宗门炼制事务边界

域：宗门
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


from dataclasses import replace


import pytest


from game.core.asset import InventoryAdjustment


from game.core.character.contracts import CharacterCreateCommand


from game.core.database import StateMutation, TransactionCommand


from game.core.location import SpaceChangeCommand


from game.core.sect_facilities import SectFacilityError


COVERS = ('game/core/sect_facilities/', 'game/core/sect_assets/', 'game/core/asset/', 'game/core/database/')


ALWAYS = False


KINDS = ("炼丹", "炼器", "炼阵")


async def _commit(core, user, request, operations):
    return await core.database.commit(
        TransactionCommand(user, request, "判据准备", tuple(operations), {})
    )


async def _prepare(core, kind, grade="01", treasure=""):
    suffix = uuid.uuid4().hex[:9]
    users = []
    for index in range(2):
        user = f"sect-craft-{suffix}-{index}"
        name = (
            "宗炼"
            + "".join(chr(0x4E00 + int(c, 16)) for c in suffix)
            + chr(0x4E20 + index)
        )
        await core.character.create(
            CharacterCreateCommand(user, "create", name, "男", (60, 30), "")
        )
        users.append(user)
    leader, crafter = users
    sect = await core.sect.create(leader, "sect", "炼宗" + suffix, (60, 30))
    await core.sect.invite(leader, crafter, "invite")
    await core.sect.accept(crafter, "accept")
    await core.location.change_space(
        SpaceChangeCommand(crafter, "enter", (crafter,), "芥子空间", sect.space_id)
    )
    defaults = {"灵植": "200001", "兽宝": "210001", "灵矿": "220032"}
    if kind == "炼阵":
        materials = [
            InventoryAdjustment(item, grade, 100000)
            for item in ("200001", "210001", "220032", "220086")
        ]
    else:
        requirements = (
            core.alchemy.requirements("100001")
            if kind == "炼丹"
            else core.forging.requirements("700001")
        )
        materials = [
            InventoryAdjustment(
                row.item_id or defaults[row.category], grade, row.quantity * 10
            )
            for row in requirements
        ]
    plan = await core.asset.plan_inventory_changes(crafter, tuple(materials))
    money = await core.asset.plan_spirit_stone_change(crafter, 10000000)
    await _commit(core, crafter, "grant", (*plan.operations, *money.operations))
    if treasure:
        for request, method in (
            ("acquire", core.innate_treasure.plan_acquire),
            ("equip", core.innate_treasure.plan_equip),
        ):
            plan = await method(crafter, treasure)
            await _commit(core, crafter, request, (plan.operation,))
    return leader, crafter, sect


async def _craft(core, user, kind, request="craft", grade="黄品", investments=None):
    if kind == "炼丹":
        return await core.sect_facilities.refine(user, request, "100001", grade)
    if kind == "炼器":
        return await core.sect_facilities.forge(user, request, "700001")
    return await core.sect_facilities.form(user, request, "530001", grade, investments)


async def _facts(core, user, sect_id):
    return (
        await core.database.list_for_user(user),
        await core.database.get_shared_entity("宗门万珍殿", sect_id),
        await core.location.current(user),
        await core.sect.membership(user),
    )


@pytest.mark.parametrize("kind", KINDS)
def test_final_write_failure_rolls_back_then_concurrent_retry_once(
    services, monkeypatch, kind
):
    async def run():
        core = services.core
        _, user, sect = await _prepare(core, kind)
        before = await _facts(core, user, sect.sect_id)
        commit = core.database.commit

        async def fail(command):
            if command.business_type == "宗门" + kind:
                command = replace(
                    command,
                    operations=(
                        *command.operations,
                        StateMutation(user, "craft_probe", "missing", {}, 999),
                    ),
                )
            return await commit(command)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", fail)
            with pytest.raises(SectFacilityError):
                await _craft(core, user, kind)
        assert await _facts(core, user, sect.sect_id) == before
        assert await core.database.committed_transaction(user, "craft") is None
        arrivals = 0
        ready = asyncio.Event()

        async def synchronize(command):
            nonlocal arrivals
            if command.business_type == "宗门" + kind:
                arrivals += 1
                if arrivals == 2:
                    ready.set()
                await asyncio.wait_for(ready.wait(), 10)
            return await commit(command)

        with monkeypatch.context() as patch:
            patch.setattr(core.database, "commit", synchronize)
            results = await asyncio.gather(
                _craft(core, user, kind), _craft(core, user, kind)
            )
        assert {r.replayed for r in results} == {False, True}
        assert replace(results[0], replayed=False) == replace(
            results[1], replayed=False
        )
        entries = (await core.sect_assets.wanzhen(user)).entries
        assert len(entries) == 1 and entries[0].quantity == 1
        contribution = (await core.character.profile(user)).sect_contribution
        assert contribution == results[0].contribution
        assert (
            await core.asset.spirit_stone_balance(user)
            == results[0].spirit_stones_after
        )

    asyncio.run(run())
