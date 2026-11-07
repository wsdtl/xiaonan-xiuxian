"""判据 战斗-133｜战丹

域：战斗
规则来源：战丹战前单颗寄存、一次性、触发不可响应、效果结果独立开窗
判什么：战前状态监听触发一次、消耗状态、恢复生效、记录“战丹触发”移除原因。
不判什么：不判具体战丹内容、品级缩放。
覆盖：game/core/combat/engine.py、game/core/combat/contracts.py。
反例：战丹触发后状态仍在，或效果完全没执行。
"""

import asyncio

import pytest

from game.core.combat import (
    CombatantSpec,
    CombatBuildRef,
    CombatRequest,
    CombatStatusSpec,
)

COVERS = ("game/core/combat/engine.py", "game/core/combat/contracts.py")
ALWAYS = False


def _target():
    return CombatantSpec(
        id="war-target",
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


def test_only_one_war_pill_can_be_prepared(services) -> None:
    first = CombatStatusSpec(
        name="丹一",
        category="增益",
        remaining_actions=1,
        duration_unit="整场战斗",
        source="丹药",
        source_name="丹一",
        metadata=(("战丹编号", "one"),),
    )
    second = CombatStatusSpec(
        name="丹二",
        category="增益",
        remaining_actions=1,
        duration_unit="整场战斗",
        source="丹药",
        source_name="丹二",
        metadata=(("战丹编号", "two"),),
    )
    actor = CombatantSpec(
        id="war-two",
        name="双丹者",
        attributes={"血气上限": 1000, "神魂上限": 1000, "精神上限": 1000, "速度": 100},
        health=100,
        prepared_statuses=(first, second),
    )
    with pytest.raises(ValueError):
        asyncio.run(
            services.core.combat.execute(
                CombatRequest((actor,), (_target(),), seed=1, action_limit=1)
            )
        )


def test_war_pill_result_opens_response_window(services) -> None:
    listener = {
        "能力": "监听事件",
        "事件": "行动开始",
        "观察角色": "来源",
        "阵营关系": "自身",
        "效果": [
            {
                "能力": "造成伤害",
                "数值": 10,
                "目标": {"能力": "选择目标", "范围": "敌方"},
            }
        ],
    }
    prepared = CombatStatusSpec(
        name="反击战丹",
        category="增益",
        remaining_actions=1,
        duration_unit="整场战斗",
        listeners=(listener,),
        source="丹药",
        source_name="反击战丹",
        metadata=(("战丹编号", "war-result"),),
    )
    actor = CombatantSpec(
        id="war-result-actor",
        name="反击者",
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
        spirit=100,
        soul=100,
        build=(CombatBuildRef("真意", "410102", "0"),),
        prepared_statuses=(prepared,),
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((actor,), (_target(),), seed=9, action_limit=1)
        )
    )
    assert any(
        event.kind == "添加状态后" and event.values.get("状态") == "眼准"
        for event in result.events
    )


def test_war_pill_triggers_once_and_removes_status(services) -> None:
    listener = {
        "能力": "监听事件",
        "事件": "行动开始",
        "观察角色": "来源",
        "阵营关系": "自身",
        "效果": [
            {
                "能力": "恢复资源",
                "资源": "血气",
                "数值": 50,
                "目标": {"能力": "选择目标", "范围": "自身"},
            }
        ],
    }
    prepared = CombatStatusSpec(
        name="测试战丹",
        category="增益",
        remaining_actions=1,
        duration_unit="整场战斗",
        listeners=(listener,),
        source="丹药",
        source_name="测试战丹",
        metadata=(("战丹编号", "war-test"),),
    )
    actor = CombatantSpec(
        id="war-actor",
        name="战丹者",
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
        spirit=100,
        soul=100,
        prepared_statuses=(prepared,),
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((actor,), (_target(),), seed=9, action_limit=1)
        )
    )
    assert any(
        event.kind == "移除状态后" and event.values.get("原因") == "战丹触发"
        for event in result.events
    )
    assert result.left.health > 100
