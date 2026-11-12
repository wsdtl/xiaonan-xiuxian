"""判据 战斗-173｜链外监听

域：战斗 / 监听
规则来源：状态、伤势、战丹、器律、环境等链外来源在事件当刻直接执行，不进入响应链（文档/设计/战斗规则总纲.md 12）
判什么：链外监听即便写了响应ID与结果窗口，也只执行一次，不会与结果窗口各跑一遍。
不判什么：不判功法/真意的结果窗口（见 战斗-172）。
覆盖：game/core/combat/engine.py、game/core/combat/mechanics.py
反例：状态监听在同一次阵法冲击里加两次状态。
"""
import random

from game.core.combat import CombatFormationSpec
from game.core.combat.models import BattleContext, Fighter, StatusState

COVERS = (
    "game/core/combat/engine.py",
    "game/core/combat/mechanics.py",
    "data/物品/内容/阵法/",
)
ALWAYS = False
ATTR = {"血气上限": 100000, "神魂上限": 100000, "精神上限": 1000}
LISTENER = {
    "能力": "监听事件",
    "事件": "阵法冲击后",
    "观察角色": "来源",
    "阵营关系": "自身",
    "效果": [
        {
            "能力": "添加状态",
            "状态": {"名称": "链外印记", "类别": "正面", "剩余行动": 3},
            "目标": {"能力": "选择目标", "范围": "自身"},
        }
    ],
    "响应ID": 9101,
    "响应方式": "结果窗口",
}


def _fighter(combatant_id: str, side: int) -> Fighter:
    return Fighter(
        id=combatant_id,
        name=combatant_id,
        side=side,
        attributes=dict(ATTR),
        health=100000,
        spirit=1000,
        soul=100000,
    )


def test_internal_listener_does_not_enter_result_window(services) -> None:
    combat = services.core.combat
    engine = combat._require_engine()
    prepared = combat._prepared_formation(
        CombatFormationSpec("530010", "黄品", position=0, target_policy="前排"),
        side=0,
        ordinal=0,
    )
    formation = engine.build(prepared)
    left = _fighter("左", 0)
    left.statuses = [
        StatusState.from_dict(
            {
                "名称": "观星",
                "类别": "正面",
                "剩余行动": 99,
                "持续单位": "整场战斗",
                "监听": [LISTENER],
            }
        )
    ]
    right = _fighter("右", 1)
    context = BattleContext(random.Random(1), left, right, {}, engine=engine)
    context.left_team = [left]
    context.right_team = [right]
    context.fighter_order = {left.id: 0, right.id: 1}
    context.formations = [formation]
    formation.next_rotation = 0
    context.action_number = 1

    engine._rotate_formations(context)
    assert len(context.pending_results) == 1, "结果窗口没开，判据失去意义"
    engine._drain_result_windows(context)
    assert not context.pending_results

    added = [
        event
        for event in context.events
        if event.kind == "添加状态后" and event.values.get("状态") == "链外印记"
    ]
    assert len(added) == 1, [dict(event.values) for event in added]
