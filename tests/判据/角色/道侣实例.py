"""判据 角色-105｜道侣实例

域：角色
规则来源：道侣实例必须有完整基础属性、武器与 6+6 构筑
判什么：任意道侣定义都能生成培养实例，属性不再来自旧属性覆盖。
不判什么：不判实际战斗胜负。
覆盖：见 COVERS。
反例：实例属性为空，或武器编号丢失。
"""
import asyncio
from dataclasses import replace

import pytest

from game.core.companion.service import _instance_value
from game.core.companion.contracts import CompanionStateError
from game.core.database import StateAddress, StateMutation, TransactionCommand

COVERS = ("game/core/companion/", "data/角色/规则/主体/道侣.json")
ALWAYS = False


def test_companion_instances_build(services) -> None:
    for index in range(1, 56):
        definition = services.core.companion.definition(f"50{index:04d}")
        instance = services.core.companion._new_instance(definition, None)
        assert instance.weapon_id == definition.weapon_id
        assert float(instance.attributes["力量"]) > 0
        assert float(instance.attributes["气血上限"]) > 0
        assert len(instance.cultivation["功法"]) == 6
        assert len(instance.cultivation["真意"]) == 6
        value = _instance_value(instance, services.core.forging)
        for category in ("功法", "真意"):
            assert instance.cultivation_grades[category] == ("01",) * 6
            assert all(row["品级"] == "01" for row in value["修行槽"][category])


def _seed(core, uid, *, changes=None):
    definition = core.companion.definition("500001")
    value = _instance_value(core.companion._new_instance(definition, None), core.forging)
    if changes:
        changes(value)
    asyncio.run(core.database.commit(TransactionCommand(uid, "seed-" + uid, "测试道侣", (
        StateMutation(uid, "companion_instance", definition.companion_id, value, 0),
        StateMutation(uid, "companion_active", "main", {"道侣编号": definition.companion_id}, 0),
        StateMutation(uid, "companion_relation", definition.companion_id,
            {"当前好感": 100, "首次圆满时间": None,
             "首次邀约时间": "2026-11-17T00:00:00+00:00", "赠礼累计": {}}, 0),
    ), {})))
    return definition


def _commit(core, uid, request, operations):
    asyncio.run(core.database.commit(TransactionCommand(uid, request, "测试培养", operations, {})))


def test_growth_breakthrough_and_law_keep_weapon_and_yellow(services, data_service):
    core = services.core
    uid = "companion-yellow-roundtrip"
    definition = _seed(core, uid)
    plan = asyncio.run(core.companion.plan_growth(uid, experience=1, weapon_experience=1))
    _commit(core, uid, "yellow-growth", plan.operations)
    # 到本境界顶点，再真实调用突破计划，核验第二条重建路径。
    current = asyncio.run(core.companion.active_instance(uid)).instance
    realm = core.growth.realm(current.realm_id)
    next_realm = core.growth.next_realm(current.realm_id)
    stage = next(stage for stage in core.forging.stages() if stage.open_law_slots)
    top = replace(current, level=realm.maximum_level, weapon_stage=stage.name)
    operation = StateMutation(uid, "companion_instance", current.companion_id,
                             _instance_value(top, core.forging), current.version)
    _commit(core, uid, "yellow-top", (operation,))
    medicine_id = next(cid for cid, row in data_service.entities("丹药").items()
                       if row.get("使用效果", {}).get("类型") == "境界突破"
                       and row["使用效果"]["目标境界"] == next_realm.realm_id)
    plan = asyncio.run(core.companion.plan_breakthrough(uid, medicine_id=medicine_id))
    _commit(core, uid, "yellow-breakthrough", plan.operations)
    current = asyncio.run(core.companion.active_instance(uid)).instance
    law_id = next(cid for cid, row in data_service.entities("器律").items()
                  if core.forging.law_allowed_stage(current.weapon_stage, row["器阶"]))
    plan = asyncio.run(core.companion.plan_weapon_law(uid, law_id=law_id, slot=1))
    _commit(core, uid, "yellow-law", plan.operations)
    current = asyncio.run(core.companion.active_instance(uid)).instance
    assert current.weapon_id == definition.weapon_id
    assert all(grades == ("01",) * 6 for grades in current.cultivation_grades.values())
    stored = asyncio.run(core.database.get(StateAddress(uid, "companion_instance", current.companion_id))).value
    assert all(row["品级"] == "01" for rows in stored["修行槽"].values() for row in rows)
    spec = asyncio.run(core.companion.combatant(uid))
    assert spec.loadout.weapon.content_id == spec.momentum.source == definition.weapon_id
    assert all(ref.power_multiplier == 1 for ref in spec.build)
    assert all(slot.grade == "01" for slot in (*spec.loadout.techniques, *spec.loadout.intents))


@pytest.mark.parametrize("bad", ("grade", "weapon", "law"))
def test_companion_rejects_unopened_grade_and_foreign_weapon(services, data_service, bad):
    core = services.core
    def corrupt(value):
        if bad == "grade":
            value["修行槽"]["功法"][0]["品级"] = "02"
        elif bad == "weapon":
            value["武器"]["编号"] = "710002"
        else:
            value["武器"]["器阶"] = next(stage.name for stage in core.forging.stages() if stage.open_law_slots)
            value["武器"]["器律"] = [next(cid for cid, row in data_service.entities("器律").items()
                if not core.forging.law_allowed_stage(value["武器"]["器阶"], row["器阶"]))]
    uid = "companion-invalid-" + bad
    _seed(core, uid, changes=corrupt)
    with pytest.raises(CompanionStateError):
        asyncio.run(core.companion.active_instance(uid))


@pytest.mark.parametrize("bad", ("slot", "gender"))
def test_incomplete_instance_is_rejected(services, bad):
    def corrupt(value):
        if bad == "slot":
            value["修行槽"]["功法"][0] = value["修行槽"]["功法"][0]["编号"]
        else:
            value.pop("性别")
    uid = "invalid-instance-" + bad
    _seed(services.core, uid, changes=corrupt)
    with pytest.raises(CompanionStateError):
        asyncio.run(services.core.companion.active_instance(uid))
