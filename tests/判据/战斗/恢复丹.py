"""判据 战斗-132｜恢复丹

域：战斗
规则来源：恢复丹边界：自动服丹、库存连续、禁疗跳过、三资源
判什么：自动服丹消耗库存并恢复；禁疗状态不消耗库存、不产生服丹事件。
不判什么：不判具体丹药品级/战外使用。
覆盖：game/core/combat/engine.py、game/core/combat/contracts.py。
反例：服丹不扣库存，或禁疗仍服丹。
"""

import asyncio

from game.core.combat import (
    CombatantSpec,
    CombatMedicineSpec,
    CombatRequest,
)

COVERS = ("game/core/combat/engine.py", "game/core/combat/contracts.py")
ALWAYS = False


def _combatant(*, statuses=(), auto=True):
    return CombatantSpec(
        id="medicine-actor",
        name="服丹者",
        attributes={
            "力量": 10,
            "血气上限": 1000,
            "气血上限": 1000,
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
        health=50,
        spirit=100,
        soul=100,
        auto_medicine=auto,
        medicine_threshold=0.9,
        inventory={"heal": 3},
        statuses=statuses,
    )


def _target():
    return CombatantSpec(
        id="medicine-target",
        name="木桩",
        attributes={
            "力量": 1,
            "气血上限": 1000000,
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


def _request(actor):
    return CombatRequest(
        (actor,),
        (_target(),),
        seed=11,
        action_limit=1,
        medicine_definitions=(
            CombatMedicineSpec("heal", "100004", "黄品", "血气", 10, 1),
        ),
        medicine_selection_strategy="缺口优先",
    )


def test_auto_medicine_consumes_inventory(services) -> None:
    actor = _combatant()
    result = asyncio.run(services.core.combat.execute(_request(actor)))
    assert result.left.health > 100
    assert result.left.consumed_items.get("heal", 0) >= 1
    assert any(event.kind == "使用丹药后" for event in result.events)


def test_soul_medicine_heals_soul(services) -> None:
    actor = _combatant()
    actor = CombatantSpec(
        id=actor.id,
        name=actor.name,
        attributes=actor.attributes,
        health=900,
        spirit=900,
        soul=100,
        auto_medicine=True,
        medicine_threshold=0.5,
        inventory={"soul-heal": 1},
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (actor,),
                (_target(),),
                seed=11,
                action_limit=1,
                medicine_definitions=(
                    CombatMedicineSpec(
                        "soul-heal", "100005", "黄品", "神魂", 10, 1
                    ),
                ),
                medicine_selection_strategy="缺口优先",
            )
        )
    )
    assert result.left.soul > 100
    assert any(
        event.kind == "使用丹药后" and event.values.get("资源") == "神魂"
        for event in result.events
    )


def test_treatment_modifiers_scale_recovery(services) -> None:
    def recovered(treatment: float) -> float:
        actor = _combatant()
        attributes = dict(actor.attributes)
        attributes.update({"治疗加成": treatment, "受疗加成": 100})
        actor = CombatantSpec(
            id=actor.id,
            name=actor.name,
            attributes=attributes,
            health=100,
            spirit=100,
            soul=100,
            auto_medicine=True,
            medicine_threshold=0.5,
            inventory={"heal": 1},
        )
        result = asyncio.run(services.core.combat.execute(_request(actor)))
        event = next(
            event for event in result.events if event.kind == "使用丹药后"
        )
        return float(event.values["实际数值"])

    assert recovered(200) == recovered(100) * 2


def test_medicine_prefers_lowest_resource(services) -> None:
    actor = _combatant()
    actor = CombatantSpec(
        id=actor.id,
        name=actor.name,
        attributes=actor.attributes,
        health=500,
        spirit=100,
        soul=900,
        auto_medicine=True,
        medicine_threshold=0.9,
        inventory={"blood": 1, "spirit": 1},
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (actor,),
                (_target(),),
                seed=11,
                action_limit=1,
                medicine_definitions=(
                    CombatMedicineSpec("blood", "100004", "黄品", "血气", 10, 1),
                    CombatMedicineSpec("spirit", "100005", "黄品", "精神", 10, 1),
                ),
                medicine_selection_strategy="缺口优先",
            )
        )
    )
    first = next(event for event in result.events if event.kind == "使用丹药后")
    assert first.values["资源"] == "精神"


def test_medicine_prefers_high_grade_same_resource(services) -> None:
    actor = _combatant()
    actor = CombatantSpec(
        id=actor.id,
        name=actor.name,
        attributes=actor.attributes,
        health=100,
        spirit=900,
        soul=900,
        auto_medicine=True,
        medicine_threshold=0.2,
        inventory={"low": 1, "high": 1},
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (actor,),
                (_target(),),
                seed=11,
                action_limit=1,
                medicine_definitions=(
                    CombatMedicineSpec("low", "100004", "黄品", "血气", 10, 1),
                    CombatMedicineSpec("high", "100004", "玄品", "血气", 10, 2),
                ),
                medicine_selection_strategy="缺口优先",
            )
        )
    )
    assert result.left.consumed_items.get("high", 0) == 1
    assert result.left.consumed_items.get("low", 0) == 0


def test_forbidden_healing_skips_medicine(services) -> None:
    actor = _combatant(
        statuses=(
            {
                "名称": "禁疗",
                "控制类型": "禁疗",
                "类别": "负面",
                "剩余行动": 1,
                "持续单位": "状态承受者行动",
            },
        )
    )
    result = asyncio.run(services.core.combat.execute(_request(actor)))
    assert not result.left.consumed_items.get("heal", 0)
    assert not any(event.kind == "使用丹药后" for event in result.events)
