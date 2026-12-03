"""判据 角色-155｜战后三资源

域：角色
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证三资源实际损耗与常驻上限落库。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


import hashlib


from datetime import datetime, timezone


import pytest


from plugins.xiuxian.game.core.character.contracts import CharacterCreateCommand


from plugins.xiuxian.game.core.companion.service import _instance_value


from plugins.xiuxian.game.core.database import StateMutation, TransactionCommand


COVERS = ('plugins/xiuxian/game/core/character/', 'plugins/xiuxian/game/core/companion/', 'plugins/xiuxian/game/core/database/', 'plugins/xiuxian/game/core/combat/standing_base.py', 'plugins/xiuxian/game/core/combat/attribute_pipeline.py')


ALWAYS = False


async def _create(core, uid, companion=True):
    digest = hashlib.sha256(uid.encode()).hexdigest()[:8]
    name = "核对" + "".join(chr(ord("甲") + int(c, 16)) for c in digest)
    await core.character.create(CharacterCreateCommand(uid, "create-" + uid, name, "男", (15, 17), ""))
    if companion:
        cid = "500011"
        definition = core.companion.definition(cid)
        value = _instance_value(core.companion._new_instance(definition, None), core.forging)
        await core.database.commit(TransactionCommand(uid, "seed-" + uid, "测试", (
            StateMutation(uid, "companion_instance", cid, value, 0),
            StateMutation(uid, "companion_active", "main", {"道侣编号": cid}, 0),
            StateMutation(uid, "companion_relation", cid, {"当前好感": 100, "首次圆满时间": None,
                "首次邀约时间": datetime.now(timezone.utc).isoformat(), "赠礼累计": {}}, 0),
        ), {}))


async def _commit(core, uid, operations, request):
    return await core.database.commit(TransactionCommand(uid, request, "测试", tuple(operations), {}))


def test_absolute_delta_caps_and_persisted_soul(services, monkeypatch):
    from plugins.xiuxian.game.core.combat import StandingBaseSources
    assert StandingBaseSources(
        creation={"血气上限": 100}, level_growth={"血气上限": 10}
    ).final_base({"血气上限": 100}) == {"血气上限": 120}
    core = services.core
    uid = "resource-caps"
    asyncio.run(_create(core, uid))
    monkeypatch.setattr(core.bloodline, "bloodline_fixed", lambda dna: {
        "血气上限": 40, "神魂上限": 50, "精神上限": 60})
    async def run():
        for service, companion in ((core.character, False), (core.companion, True)):
            with pytest.raises(TypeError, match="soul"):
                await service.plan_battle_settlement(uid, health=1, spirit=1)
            with pytest.raises(TypeError, match="soul_delta"):
                await service.plan_battle_delta(uid, health_delta=-1, spirit_delta=-1)
            spec = await service.combatant(uid)
            plan = await service.plan_battle_settlement(uid, health=1e6, soul=1e6, spirit=1e6)
            await _commit(core, uid, (plan.operation,) if companion else plan.operations, "caps-" + str(companion))
            read = await core.companion.active_instance(uid) if companion else await core.character.profile(uid)
            resources = read.instance.resources if companion else dict(read.resources)
            for name in ("血气", "神魂", "精神"):
                assert resources[name] == pytest.approx(spec.attributes[name + "上限"])
            delta = await service.plan_battle_delta(uid, health_delta=-7, soul_delta=-11, spirit_delta=-13)
            await _commit(core, uid, (delta.operation,) if companion else delta.operations, "delta-" + str(companion))
            read = await core.companion.active_instance(uid) if companion else await core.character.profile(uid)
            resources = read.instance.resources if companion else dict(read.resources)
            assert resources["神魂"] == pytest.approx(spec.attributes["神魂上限"] - 11)
            assert delta.soul == resources["神魂"]
    asyncio.run(run())


@pytest.mark.parametrize(("value", "expected"), [(0.004, 0), (0.005, 0.01)])
def test_battle_resources_use_the_same_cent_in_storage(services, value, expected):
    core = services.core
    uid = "resource-precision"

    async def run():
        await _create(core, uid)
        for service, companion in ((core.character, False), (core.companion, True)):
            plan = await service.plan_battle_settlement(uid, health=value, soul=value, spirit=value)
            operations = (plan.operation,) if companion else plan.operations
            await _commit(core, uid, operations, f"precision-{companion}")
            read = await core.companion.active_instance(uid) if companion else await core.character.profile(uid)
            resources = read.instance.resources if companion else read.resources
            assert dict(resources) == {"血气": expected, "神魂": expected, "精神": expected}

    asyncio.run(run())
