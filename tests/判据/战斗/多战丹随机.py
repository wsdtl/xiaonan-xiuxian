"""判据 战斗-137｜多战丹随机

域：战斗
规则来源：多个战丹同一事件满足条件时，各自触发，顺序随机，不按响应ID
判什么：同一次受到伤害后，两颗战丹都生效，触发顺序可由随机种子改变。
不判什么：不判具体战丹效果强度。
覆盖：game/core/combat/engine.py、game/core/combat/mechanics.py。
反例：只触发一颗，或顺序固定按响应ID。
"""
import asyncio

from game.core.combat import CombatantSpec, CombatRequest, CombatStatusSpec

COVERS = ("game/core/combat/engine.py", "game/core/combat/mechanics.py")
ALWAYS = False


def _status(name: str, mark: str, observer: str) -> CombatStatusSpec:
    listener = {
        "能力": "监听事件",
        "事件": "受到伤害后",
        "观察角色": observer,
        "阵营关系": "自身",
        "效果": [
            {
                "能力": "添加状态",
                "状态": {
                    "名称": mark,
                    "类别": "增益",
                    "剩余行动": 1,
                    "持续单位": "状态承受者行动",
                },
                "目标": {"能力": "选择目标", "范围": "自身"},
            }
        ],
    }
    return CombatStatusSpec(
        name=name,
        category="增益",
        remaining_actions=1,
        duration_unit="整场战斗",
        listeners=(listener,),
        source="丹药",
        source_name=name,
        metadata=(("战丹编号", mark),),
    )


def _combatant(combat_id: str, mark: str, health: float, speed: float):
    observer = "来源" if speed > 50 else "承受者"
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
        prepared_statuses=(
            _status("甲丹" if speed > 50 else "乙丹", mark, observer),
        ),
    )


def _order(services, seed: int) -> list[str]:
    left = _combatant("war-a", "甲印", 100000, 100)
    right = _combatant("war-b", "乙印", 100000, 1)
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((left,), (right,), seed=seed, action_limit=1)
        )
    )
    return [
        str(event.values.get("状态"))
        for event in result.events
        if event.kind == "添加状态后"
        and event.values.get("状态") in {"甲印", "乙印"}
    ]


def test_two_war_pills_trigger_and_order_varies(services) -> None:
    orders = {tuple(_order(services, seed)) for seed in range(1, 7)}
    assert all(set(order) == {"甲印", "乙印"} for order in orders), orders
    assert len(orders) > 1, orders
