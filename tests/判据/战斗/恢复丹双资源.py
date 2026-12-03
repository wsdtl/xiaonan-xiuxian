"""判据 战斗-197｜恢复丹双资源

域：战斗
规则来源：物品效果定义「恢复血气神魂」声明血气、神魂两项恢复。
判什么：正式双资源恢复丹由任一资源的缺口触发，两项各按自身上限和倍率结算，每次只扣一颗。两项均满时不消耗。
不判什么：不判战外服丹与灵宝加成。
反例：血气已满、神魂不足时无法使用正式双资源恢复丹。
"""

import asyncio
import json
from dataclasses import replace

import pytest

from plugins.xiuxian.game.core.combat import CombatantSpec, CombatMedicineSpec, CombatReportSpec, CombatRequest

COVERS = (
    "plugins/xiuxian/game/core/combat/engine.py",
    "plugins/xiuxian/game/core/combat/contracts.py",
    "plugins/xiuxian/game/core/medicine/service.py",
    "plugins/xiuxian/data/物品/定义/效果.json",
    "plugins/xiuxian/data/物品/内容/丹药/恢复丹/",
)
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
                report=CombatReportSpec(),
                medicine_selection_strategy="缺口优先",
            )
        )
    )


def test_dual_recovery_directory_pool_matches_formal_effect(data_service):
    assert set(data_service.pool_members(("恢复丹-血气神魂",), "丹药")) == {
        "100004", "100005", "100006",
    }
    assert "恢复丹-血气" not in data_service.pools()


@pytest.mark.parametrize("medicine_id", ("100004", "100005", "100006"))
def test_catalog_dual_recovery_can_fill_either_resource(services, medicine_id):
    medicine = services.core.medicine.recovery(medicine_id, "01")
    assert set(medicine.recovery_percentages) == {"血气", "神魂"}
    assert medicine.recovery_percentages["血气"] == medicine.recovery_percentages["神魂"] > 0
    spec = CombatMedicineSpec(
        "dual-heal", medicine.medicine_id, medicine.grade_id,
        medicine.recovery_percentages, medicine.grade_order,
    )
    recovered = 1000 * next(iter(medicine.recovery_percentages.values())) / 100
    for health, soul in ((100, 100), (100, 1000), (1000, 100), (1000, 1000)):
        result = _run(services, replace(_actor(soul=soul), health=health), spec)
        expected = {"血气": min(1000 - health, recovered), "神魂": min(1000 - soul, recovered)}
        uses = [event for event in result.events if event.kind == "使用丹药后"]
        if health == soul == 1000:
            assert not uses
            assert not result.left.consumed_items
            continue
        assert len(uses) == 1
        rows = uses[0].values["恢复明细"]
        assert len(rows) == 2
        assert {row["资源"]: row["实际数值"] for row in rows} == pytest.approx(expected)
        assert dict(result.left.consumed_items) == {"dual-heal": 1}


def test_dual_recovery_selection_and_consumption(services) -> None:
    actor = _actor(soul=100)
    spec = CombatMedicineSpec("dual-heal", "100004", "黄品", {"血气": 10, "神魂": 8.0}, 1)
    result = _run(services, actor, spec)
    assert result.left.health > 100
    assert result.left.soul > 100
    event = next(e for e in result.events if e.kind == "使用丹药后")
    assert "神魂" in event.tags
    assert [(row["资源"], row["实际数值"]) for row in event.values["恢复明细"]] == [("血气", 100), ("神魂", 80)]
    full_blood = _run(services, replace(actor, health=1000), spec)
    assert full_blood.left.health == 1000 and full_blood.left.soul > 100
    uses = [e for e in full_blood.events if e.kind == "使用丹药后"]
    assert len(uses) == 1
    assert uses[0].amount == 80
    soul_event = next(e for e in full_blood.events
                      if e.kind == "资源恢复后" and e.values.get("资源") == "神魂")
    assert soul_event.values["变化前数值"] == 100
    assert soul_event.values["变化后数值"] == full_blood.left.soul
    assert [(row["资源"], row["实际数值"]) for row in uses[0].values["恢复明细"]] == [("血气", 0), ("神魂", 80)]
    assert soul_event.amount == full_blood.left.soul - 100 == 80

    # 两颗均能补满时，不为同一恢复结果消耗溢出更多的高品丹。
    small = CombatMedicineSpec("small", "100005", "01", {"血气": 15, "神魂": 15}, 1)
    large = CombatMedicineSpec("large", "100005", "05", {"血气": 30, "神魂": 30}, 5)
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
        medicine_definitions=(CombatMedicineSpec("dual-heal", "100005", "01", {"血气": 15, "神魂": 15}, 1),),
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
        "pill": CombatMedicineSpec("pill", "100005", "01", {"血气": 10}, 1),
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


def test_single_resource_medicine_keeps_other_resource(services) -> None:
    actor = _actor(soul=100)
    spec = CombatMedicineSpec("dual-heal", "100004", "黄品", {"血气": 10}, 1)
    result = _run(services, actor, spec)
    assert result.left.health > 100
    assert result.left.soul == 100
    use = next(event for event in result.events if event.kind == "使用丹药后")
    assert [row["资源"] for row in use.values["恢复明细"]] == ["血气"]



def test_medicine_reports_shared_treatment_multiplier(services):
    actor = _actor()
    actor = replace(actor, attributes={**actor.attributes, "治疗加成": 200})
    medicine = CombatMedicineSpec("dual-heal", "100004", "黄品", {"血气": 10, "神魂": 8}, 1)
    result = _run(services, actor, medicine)
    event = next(event for event in result.events if event.kind == "使用丹药后")
    assert [(row["资源"], row["实际数值"], row["治疗倍率"])
            for row in event.values["恢复明细"]] == [("血气", 200, 2), ("神魂", 160, 2)]
    report = json.loads(json.dumps(result.report))
    use = next(row for row in report["events"] if row["kind"] == "使用丹药后")
    detail = next(row for row in use["details"] if row["label"] == "恢复明细")
    assert detail["display"] == "血气 200（2 倍）、神魂 160（2 倍）"
    assert detail["value"] == event.values["恢复明细"]
    animation = services.core.combat.build_report_animation(report)
    items = [row for row in animation["events"] if row.get("animation") == "item"]
    assert len(items) == 1
    assert items[0]["kind"] == "使用丹药前"
    outcome = next(row for row in animation["events"] if row.get("kind") == "使用丹药后")
    assert outcome["type"] == "notice"
    assert detail["display"] in outcome["text"]
    recovery = [
        row for row in animation["events"]
        if row.get("kind") in ("恢复后", "资源恢复后")
    ]
    assert [row["resource"] for row in recovery] == ["health", "soul"]
    assert all(items[0]["seq"] < row["seq"] < outcome["seq"] for row in recovery)

@pytest.mark.parametrize(("percent", "receive", "expected"), [
    (8, 0, 0), (0.0004, 100, 0), (0.0005, 100, 0.01),
])
def test_auto_medicine_requires_recovery_at_settlement_precision(services, percent, receive, expected):
    actor = _actor()
    actor = replace(actor, attributes={**actor.attributes, "受疗加成": receive})
    spec = CombatMedicineSpec("dual-heal", "100004", "01", {"血气": percent, "神魂": percent})
    result = _run(services, actor, spec)
    uses = [event for event in result.events if event.kind == "使用丹药后"]
    assert result.left.soul == 100 + expected
    if expected:
        assert dict(result.left.consumed_items) == {"dual-heal": 1}
        use, = uses
        assert use.amount == 0.02
    else:
        assert not uses and not result.left.consumed_items
        assert result.left.inventory["dual-heal"] == 1
