"""判据 炼制-002｜个人炼制事务边界

域：炼制
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


from dataclasses import replace


import uuid


import pytest

from launch.adapter.local import LocalEventHandler
from plugins.xiuxian.game import app, cmd  # noqa: F401 - 装载命令注册


from plugins.xiuxian.game.core.asset import InventoryAdjustment


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.database import StateMutation, TransactionCommand


from plugins.xiuxian.game.core.alchemy import AlchemyConflictError
from plugins.xiuxian.game.core.crafting import plan_craft_cost


from plugins.xiuxian.game.core.forging import ForgingConflictError


from plugins.xiuxian.game.core.formation import FormationConflictError


COVERS = (
    "plugins/xiuxian/game/core/crafting.py",
    "plugins/xiuxian/game/core/alchemy/",
    "plugins/xiuxian/game/core/forging/",
    "plugins/xiuxian/game/core/formation/",
    "plugins/xiuxian/game/core/asset/",
    "plugins/xiuxian/game/core/database/",
    "plugins/xiuxian/game/cmd/炼制/",
    "plugins/xiuxian/game/features/liandan/",
    "plugins/xiuxian/game/features/lianqi/",
    "plugins/xiuxian/game/features/lianzhen/",
)


ALWAYS = False


async def _create(core):
    suffix = uuid.uuid4().hex[:10]
    user = "craft-" + suffix
    name = "炼者" + "".join(chr(ord("甲") + int(c, 16)) for c in suffix)
    await core.character.create(CharacterCreateCommand(user, "create-" + user, name, "男", (60, 30), ""))
    return user


async def _grant(core, user, materials):
    plan = await core.asset.plan_inventory_changes(user, tuple(materials))
    money = await core.asset.plan_spirit_stone_change(user, 100000)
    await core.database.commit(TransactionCommand(user, "grant", "判据准备", plan.operations + money.operations, {}))


async def _prepare(core, kind, quantity=1, grade="01", treasure=""):
    user = await _create(core)
    if kind == "炼丹":
        requirements = core.alchemy.requirements("100001", quantity)
    elif kind == "炼器":
        requirements = core.forging.requirements("702001", quantity)
    else:
        requirements = ()
    defaults = {"灵植": "200001", "兽宝": "210001", "灵矿": "220032"}
    if kind == "炼阵":
        materials = [InventoryAdjustment(item, grade, count) for item, count in
                     (("210001", 100), ("200001", 100), ("220032", 100), ("220086", 100))]
    else:
        materials = [InventoryAdjustment(row.item_id or defaults[row.category], grade, row.quantity) for row in requirements]
    await _grant(core, user, materials)
    if treasure:
        for request, method in (("acquire", core.innate_treasure.plan_acquire), ("equip", core.innate_treasure.plan_equip)):
            plan = await method(user, treasure)
            await core.database.commit(TransactionCommand(user, request, "判据准备", (plan.operation,), {}))
    return user


async def _craft(core, user, kind, request="craft", quantity=1):
    if kind == "炼丹":
        return await core.alchemy.refine(user, request, "100001", quantity=quantity)
    if kind == "炼器":
        return await core.forging.forge(user, request, "702001", quantity)
    return await core.formation.form(user, request, "530001", "黄品")


class _CostRules:
    def cost(self, kind: str, key: str) -> int:
        assert (kind, key) == ("炼丹", "黄品")
        return 10


def test_craft_cost_plan_is_shared() -> None:
    plan = plan_craft_cost(_CostRules(), "炼丹", "黄品", 3, 29)
    assert (plan.unit_cost, plan.quantity, plan.total_cost) == (10, 3, 30)
    assert plan.stones == 29 and not plan.affordable
    assert plan_craft_cost(None, "炼丹", "黄品", 3, 0).affordable
    assert plan_craft_cost(None, "炼丹", "黄品", 3, 0).total_cost == 0


def test_registered_craft_failures_do_not_write(services, monkeypatch):
    monkeypatch.setattr(app, "_STATE", {"services": services, "save_log_id": None})

    async def run():
        core = services.core
        user = await _create(core)
        saved = await core.database.list_for_user(user)
        for index, command in enumerate(("炼丹 {", "炼器 702001 0", "炼阵 530001 黄品 1 1 1")):
            request = f"craft-denied-{index}"
            response = await LocalEventHandler.dispatch(
                game_user_id=user, raw_message=command, event_id=request,
            )
            assert response.matched and len(response.replies) == 1
            assert await core.database.committed_transaction(user, request) is None
        assert await core.database.list_for_user(user) == saved

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["炼丹", "炼器", "炼阵"])
def test_last_sql_failure_rolls_back_then_retry_delivers_once(services, monkeypatch, kind):
    async def run():
        core = services.core
        user = await _prepare(core, kind)
        saved = await core.database.list_for_user(user)
        if kind == "炼阵":
            entries = tuple((await core.asset.snapshot(user)).entries)
            core_id = core.data.entity("阵法", "530001")["阵核"][0]
            without_core = tuple(entry for entry in entries if entry.content_id != core_id)
            assert not core.formation.assess("530001", "黄品", without_core).can_form
        commit = core.database.commit
        if kind == "炼丹":
            from plugins.xiuxian.game.core.database import LocationMutation
            origin = await core.location.current(user)
            async def leave_facility(command):
                if command.business_type == kind:
                    current = await core.location.current(user)
                    await commit(TransactionCommand(user, "leave", "判据准备", (
                        LocationMutation(user, (15, 17), current.version),
                    ), {}))
                return await commit(command)
            with monkeypatch.context() as patch:
                patch.setattr(core.database, "commit", leave_facility)
                with pytest.raises(AlchemyConflictError):
                    await _craft(core, user, kind, request="location-conflict")
            assert await core.database.list_for_user(user) == saved
            assert await core.database.committed_transaction(user, "location-conflict") is None
            current = await core.location.current(user)
            await commit(TransactionCommand(user, "return", "判据准备", (
                LocationMutation(user, origin.xy, current.version),
            ), {}))
        attempted = []
        async def failing(command):
            if command.business_type == kind:
                attempted.append(command)
                if len(attempted) == 1:
                    command = replace(command, operations=(*command.operations,
                        StateMutation(user, "craft_probe", "missing", {}, 999)))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", failing)
        with pytest.raises((AlchemyConflictError, ForgingConflictError, FormationConflictError)):
            await _craft(core, user, kind)
        assert await core.database.list_for_user(user) == saved
        assert await core.database.committed_transaction(user, "craft") is None
        result = await _craft(core, user, kind)
        assert not result.replayed and result.quantity_after - result.quantity_before == 1
        saved = await core.database.list_for_user(user)
        assert (await _craft(core, user, kind)).replayed
        assert await core.database.list_for_user(user) == saved
    asyncio.run(run())
