"""判据 战斗-139｜战丹嵌套执行

域：战斗
规则来源：战丹满足条件立即嵌在当前事件体内执行，然后回到普通事件应式
判什么：受到伤害后，战丹标记先嵌套结算，事件应式 410104 后结算；两者窗口不同。
不判什么：不判战丹具体效果与伤害数值。
覆盖：game/core/combat/engine.py、game/core/combat/mechanics.py、data/战斗/内容/真意/600001-体术之道/410104。
反例：把战丹当成普通响应条目插到事件链里，或事件应式先跑。
"""
import asyncio

from game.core.combat import (
    CombatBuildRef,
    CombatantSpec,
    CombatRequest,
    CombatStatusSpec,
)

COVERS = (
    "game/core/combat/engine.py",
    "game/core/combat/mechanics.py",
    "data/战斗/内容/真意/600001-体术之道/410104",
)
ALWAYS = False


def _war() -> CombatStatusSpec:
    listener = {
        "能力": "监听事件",
        "事件": "受到伤害后",
        "观察角色": "承受者",
        "阵营关系": "自身",
        "效果": [
            {
                "能力": "添加状态",
                "状态": {
                    "名称": "战丹先手",
                    "类别": "增益",
                    "剩余行动": 1,
                    "持续单位": "状态承受者行动",
                },
                "目标": {"能力": "选择目标", "范围": "自身"},
            }
        ],
    }
    return CombatStatusSpec(
        name="先手战丹",
        category="增益",
        remaining_actions=1,
        duration_unit="整场战斗",
        listeners=(listener,),
        source="丹药",
        source_name="先手战丹",
        metadata=(("战丹编号", "before-event"),),
    )


def _combatant(combat_id: str, health: float, speed: float, *, build=()):
    return CombatantSpec(
        id=combat_id,
        name=combat_id,
        attributes={
            "力量": 10,
            "血气上限": 100000,
            "气血上限": 100000,
            "神魂上限": 100000,
            "精神上限": 100000,
            "防御": 0,
            "速度": speed,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=health,
        spirit=100000,
        soul=100000,
        build=build,
    )


def test_war_pill_executes_nested_inside_event(services) -> None:
    victim = _combatant(
        "before-victim",
        100000,
        1,
        build=(CombatBuildRef("真意", "410104", "0"),),
    )
    victim = CombatantSpec(
        id=victim.id,
        name=victim.name,
        attributes=victim.attributes,
        health=victim.health,
        spirit=victim.spirit,
        soul=victim.soul,
        build=victim.build,
        prepared_statuses=(_war(),),
    )
    attacker = _combatant("before-attacker", 100000, 100)
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((victim,), (attacker,), seed=7, action_limit=1)
        )
    )
    marker = next(
        index
        for index, event in enumerate(result.events)
        if event.kind == "添加状态后"
        and event.values.get("状态") == "战丹先手"
    )
    response = next(
        index
        for index, event in enumerate(result.events)
        if event.kind == "追加攻击后"
    )
    marker_event = result.events[marker]
    response_event = result.events[response]
    assert marker < response
    assert marker_event.values.get("链窗口") == "战丹"
    assert "战丹" not in str(marker_event.values.get("响应条目") or "")
    assert response_event.values.get("链窗口") == "事件"
    assert response_event.values.get("响应ID") == 104
