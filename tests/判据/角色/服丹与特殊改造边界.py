"""判据 角色-160｜服丹与特殊改造边界

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证真实服务链的回滚、去重或归属底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import uuid


from dataclasses import replace


from datetime import datetime, timezone


import pytest


from game.core.asset import InventoryAdjustment


from game.core.character.contracts import CharacterCreateCommand


from game.core.companion.service import _instance_value


from game.core.database import StateAddress, StateMutation, TransactionCommand


from game.features.fudan import MedicineUseRequest, MedicineFeatureError, MedicineFeatureConflictError


from game.features.fanben import FanbenError, FanbenConflictError


from game.features.yixing import YixingError, YixingConflictError


from game.features.xigen import XigenError, XigenConflictError


from game.features.butian import ButianError, ButianConflictError


from game.features.renwu_peiyang import CharacterBreakthroughRequest


from game.features.daolv_peiyang import CompanionBreakthroughRequest


COVERS = ('game/core/character/', 'game/core/companion/', 'game/core/bloodline/', 'game/core/player_state/', 'game/core/asset/', 'game/core/database/', 'game/features/fudan/', 'game/features/yixing/')


ALWAYS = False


ERRORS = (MedicineFeatureError, MedicineFeatureConflictError, FanbenError, FanbenConflictError,
          YixingError, YixingConflictError, XigenError, XigenConflictError, ButianError, ButianConflictError)


SPECIAL = {"易形": ("160004", (60, 52), "两仪易形"), "化形": ("160005", (60, 52), "返本还元"),
           "洗根": ("160006", (42, 53), "灵根重铸"), "人物补天": ("160002", (58, 89), "九霄补天"),
           "道侣补天": ("160002", (58, 89), "九霄补天")}


async def _commit(core, person, request, operations):
    return await core.database.commit(TransactionCommand(person, request, "判据准备", tuple(operations), {}))


async def _person(services, xy=(60, 52)):
    core = services.core; suffix = uuid.uuid4().hex[:10]
    person = "medicine-" + suffix
    name = "服丹" + "".join(chr(0x4e00 + int(char, 16)) for char in suffix)
    await core.character.create(CharacterCreateCommand(person, "create", name, "男", xy, ""))
    return person


async def _mate(core, person, companion_id="500001", active_version=0):
    definition = core.companion.definition(companion_id)
    instance = core.companion._new_instance(definition, None)
    resources = dict(instance.resources); resources["血气"] = 1
    instance = replace(instance, resources=resources)
    await _commit(core, person, "mate-" + companion_id, (
        StateMutation(person, "companion_instance", companion_id, _instance_value(instance, core.forging), 0),
        StateMutation(person, "companion_active", "main", {"道侣编号": companion_id}, active_version),
        StateMutation(person, "companion_relation", companion_id, {"当前好感": 100, "首次圆满时间": None,
            "首次邀约时间": datetime.now(timezone.utc).isoformat(), "赠礼累计": {}}, 0)))
    return companion_id


async def _prepare(services, kind):
    core = services.core
    person = await _person(services, SPECIAL[kind][1] if kind in SPECIAL else (60, 52))
    item = SPECIAL[kind][0] if kind in SPECIAL else ("120001" if "战丹" in kind else "100004")
    grade = "" if kind in SPECIAL else "01"
    plan = await core.asset.plan_inventory_changes(person, (InventoryAdjustment(item, grade, 3),))
    await _commit(core, person, "grant", plan.operations)
    snapshot = await core.database.get(StateAddress(person, "character", "main"))
    value = dict(snapshot.value); value["资源"] = {**value["资源"], "血气": 1}
    if kind == "人物补天":
        value["等级"] = core.growth.realm(value["境界"]).maximum_level
    await _commit(core, person, "injure", (StateMutation(person, "character", "main", value, snapshot.version),))
    if kind.startswith("道侣"):
        await _mate(core, person)
    if kind.endswith("补天"):
        if kind.startswith("道侣"):
            raw = await core.database.get(StateAddress(person, "companion_instance", "500001"))
            value = dict(raw.value)
            value["等级"] = core.growth.realm(value["境界"]).maximum_level
            await _commit(core, person, "mate-top", (StateMutation(person, "companion_instance", "500001", value, raw.version),))
            await services.features.daolv_peiyang.breakthrough(CompanionBreakthroughRequest(person, "pure-breakthrough"))
        else:
            await services.features.renwu_peiyang.breakthrough(CharacterBreakthroughRequest(person, "pure-breakthrough"))
    return person, item


async def _perform(services, person, kind, request="use"):
    if kind == "易形": return await services.features.yixing.change(person, request)
    if kind == "化形": return await services.features.fanben.change(person, request, "精灵族")
    if kind == "洗根": return await services.features.xigen.change(person, request)
    if kind.endswith("补天"):
        return await services.features.butian.apply(person, request, kind[:2], "510002", "140002")
    return await services.features.fudan.use(MedicineUseRequest(person, request, kind[:2],
        "120001" if "战丹" in kind else "100004"))


async def _facts(core, person):
    return tuple((row.address, row.value, row.version) for row in await core.database.list_for_user(person))


@pytest.mark.parametrize("kind", ('人物恢复', '道侣恢复', '易形'))
def test_delivery_replay_and_failed_last_write(services, monkeypatch, kind):
    async def run():
        core = services.core; person, item = await _prepare(services, kind)
        before = await _facts(core, person); commit = core.database.commit
        async def fail(command):
            if command.request_id == "use":
                command = replace(command, operations=command.operations + (StateMutation(person, "last", "main", {}, 999),))
            return await commit(command)
        monkeypatch.setattr(core.database, "commit", fail)
        with pytest.raises(ERRORS): await _perform(services, person, kind)
        assert await _facts(core, person) == before
        monkeypatch.setattr(core.database, "commit", commit)
        first = await _perform(services, person, kind)
        assert not first.replayed
        saved = await _facts(core, person)
        replay = await _perform(services, person, kind)
        assert replay == replace(first, replayed=True)
        assert await _facts(core, person) == saved
        assert sum(row.quantity for row in await core.asset.inventory_stacks(person, item)) == 2
    asyncio.run(run())
