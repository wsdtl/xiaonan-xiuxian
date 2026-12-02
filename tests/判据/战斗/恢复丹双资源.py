"""判据 战斗-197｜恢复丹双资源

域：战斗
规则来源：气血恢复丹同时恢复血气与神魂（效果「恢复血气神魂」）
判什么：带神魂比例的恢复丹在自动服丹时同时抬高血气与神魂；不带神魂比例的单资源恢复丹只回血气。
不判什么：不判战外服丹与灵宝加成。
覆盖：game/core/combat/engine.py、game/core/combat/contracts.py。
反例：气血丹只回血气，神魂不动。
"""

import asyncio
from dataclasses import replace

from plugins.xiuxian.game.core.combat import CombatantSpec, CombatMedicineSpec, CombatRequest

COVERS = ("plugins/xiuxian/game/core/combat/engine.py", "plugins/xiuxian/game/core/combat/contracts.py")
ALWAYS = False


def _actor(*, soul=100):
    return CombatantSpec(
        id="dual-recovery-actor",
        name="服丹者",
        attributes={
            "力量": 10,
            "血气上限": 1000,
            "神魂上限": 1000,
            "精神上限": 1000,
            "防御": 0,
            "速度": 100,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=100,
        spirit=900,
        soul=soul,
        auto_medicine=True,
        medicine_threshold=0.5,
        inventory={"dual-heal": 1},
    )


def _target():
    return CombatantSpec(
        id="dual-recovery-target",
        name="木桩",
        attributes={
            "力量": 1,
            "血气上限": 1000000,
            "神魂上限": 1000000,
            "精神上限": 1000000,
            "防御": 0,
            "速度": 1,
            "命中率": 0,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=1000000,
    )


def _run(services, actor, spec):
    return asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (actor,),
                (_target(),),
                seed=11,
                action_limit=1,
                medicine_definitions=(spec,),
                medicine_selection_strategy="缺口优先",
            )
        )
    )


def test_blood_medicine_also_restores_soul(services) -> None:
    actor = _actor(soul=100)
    spec = CombatMedicineSpec("dual-heal", "100004", "黄品", "血气", 10, 1, 8.0)
    result = _run(services, actor, spec)
    assert result.left.health > 100
    assert result.left.soul > 100
    event = next(e for e in result.events if e.kind == "使用丹药后")
    assert "神魂" in event.tags
    assert event.values.get("神魂实际数值", 0) > 0
    full_blood = _run(services, replace(actor, health=1000), spec)
    assert full_blood.left.health == 1000 and full_blood.left.soul > 100
    uses = [e for e in full_blood.events if e.kind == "使用丹药后"]
    assert len(uses) == 1
    assert uses[0].amount == 0
    assert uses[0].values["资源"] == "血气"
    assert uses[0].values["变化前数值"] == uses[0].values["变化后数值"] == 1000
    assert uses[0].values["实际数值"] == 0
    soul_event = next(e for e in full_blood.events
                      if e.kind == "资源恢复后" and e.values.get("资源") == "神魂")
    assert soul_event.values["变化前数值"] == 100
    assert soul_event.values["变化后数值"] == full_blood.left.soul
    assert soul_event.amount == uses[0].values["神魂实际数值"] == full_blood.left.soul - 100

    # 两颗均能补满时，不为同一恢复结果消耗溢出更多的高品丹。
    small = CombatMedicineSpec("small", "100005", "01", "血气", 15, 1, 15)
    large = CombatMedicineSpec("large", "100005", "05", "血气", 30, 5, 30)
    selected = asyncio.run(services.core.combat.execute(CombatRequest(
        (replace(actor, health=900, soul=900, medicine_threshold=.95,
                 inventory={"small": 1, "large": 1}),),
        (_target(),), seed=11, action_limit=1,
        medicine_definitions=(large, small), medicine_selection_strategy="缺口优先",
    )))
    # 共享库存不共享人物专属的冻结恢复倍率。
    boosted = replace(actor, id="boosted", inventory_owner_id="shared",
                      medicine_multiplier=1.15, medicine_threshold=.2,
                      inventory={"dual-heal": 2})
    unboosted = replace(actor, id="unboosted", inventory_owner_id="shared",
                        medicine_multiplier=1, medicine_threshold=.2, inventory={})
    shared_result = asyncio.run(services.core.combat.execute(CombatRequest(
        (boosted, unboosted), (_target(),), seed=11, action_limit=2,
        medicine_definitions=(CombatMedicineSpec("dual-heal", "100005", "01", "血气", 15, 1, 15),),
        medicine_selection_strategy="缺口优先",
    )))
    shared = {row.id: row for row in shared_result.left_results}
    assert shared["boosted"].health == 272.5 and shared["boosted"].soul == 272.5
    assert shared["unboosted"].health == 250 and shared["unboosted"].soul == 250
    assert sum(sum(row.consumed_items.values()) for row in shared.values()) == 2

    assert dict(selected.left.consumed_items) == {"small": 1}
    assert selected.left.health == 1000 and selected.left.soul == 1000

    from pathlib import Path
    import runpy
    scene = runpy.run_path(str(Path(__file__).with_name("响应预算边界.py")))["_scene"]
    engine, context, controlled, target = scene(services)
    controlled.health = 100
    controlled.auto_medicine = True
    controlled.medicine_threshold = .5
    controlled.inventory = {"pill": 4}
    context.medicine_definitions = {
        "pill": CombatMedicineSpec("pill", "100005", "01", "血气", 10, 1),
    }
    controlled.passives = [{"节点": {"能力": "监听事件", "事件": "使用丹药后",
        "响应方式": "内部触发", "响应ID": 701, "效果": [{"能力": "添加状态",
        "目标": {"能力": "选择目标", "范围": "自身"},
        "状态": {"名称": "眩晕", "控制类型": "眩晕", "剩余行动": 2}}]},
        "监听键": "medicine-control", "来源类别": "器律", "结算顺序": 1}]
    context.mark_listener_index_dirty()
    engine._use_medicine(context, controlled)
    assert engine._action_restricted(context, controlled, "使用丹药")
    assert controlled.consumed_items == {"pill": 1}
    assert controlled.inventory == {"pill": 3} and controlled.health == 200


def test_blood_medicine_without_soul_ratio_keeps_soul(services) -> None:
    actor = _actor(soul=100)
    spec = CombatMedicineSpec("dual-heal", "100004", "黄品", "血气", 10, 1)
    result = _run(services, actor, spec)
    assert result.left.health > 100
    assert result.left.soul == 100



def test_medicine_reports_resource_specific_multipliers(services):
    actor = _actor()
    actor = replace(actor, attributes={**actor.attributes, "治疗效果": 200})
    medicine = CombatMedicineSpec("dual-heal", "100004", "黄品", "血气", 10, 1, 8)
    result = _run(services, actor, medicine)
    event = next(event for event in result.events if event.kind == "使用丹药后")
    assert event.values["治疗倍率"] == 2
    assert event.values["神魂治疗倍率"] == 1
    assert event.values["实际数值"] == 200
    assert event.values["神魂实际数值"] == 80
