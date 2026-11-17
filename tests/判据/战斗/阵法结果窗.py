"""判据 战斗-172｜阵法结果窗

域：战斗 / 阵法
规则来源：冲击结果进入结果窗口，可被观察与响应（文档/设计/战斗规则总纲.md 21）
判什么：轮转产出一份「阵法冲击后」结果批次（含实际数值与伤害前后血气），事件窗口与结果窗口的监听都能接住。
不判什么：不判冲击数值、检测倍率与监听名额。
覆盖：game/core/combat/formation_mechanism.py、game/core/combat/engine.py、data/物品/内容/阵法/
反例：结果窗口的监听永远收不到阵法冲击。
"""
import random

import pytest

from game.core.combat import CombatFormationSpec
from game.core.combat.models import BattleContext, Fighter

COVERS = (
    "game/core/combat/formation_mechanism.py",
    "game/core/combat/engine.py",
    "data/物品/内容/阵法/",
)
ALWAYS = False
ATTR = {"血气上限": 100000, "神魂上限": 100000, "精神上限": 1000}


def _listener(mode: str, status_name: str, response_id: int) -> dict:
    return {
        "能力": "监听事件",
        "事件": "阵法冲击后",
        "观察角色": "来源",
        "阵营关系": "自身",
        "效果": [
            {
                "能力": "添加状态",
                "状态": {"名称": status_name, "类别": "正面", "剩余行动": 3},
                "目标": {"能力": "选择目标", "范围": "自身"},
            }
        ],
        "响应ID": response_id,
        "响应方式": mode,
    }


def _fighter(combatant_id: str, side: int, listeners: list[dict]) -> Fighter:
    fighter = Fighter(
        id=combatant_id,
        name=combatant_id,
        side=side,
        attributes=dict(ATTR),
        health=100000,
        spirit=1000,
        soul=100000,
    )
    fighter.passives = [
        {
            "节点": node,
            "监听键": f"测试被动{index}",
            "来源类别": "真意",
            "结算顺序": index + 1,
            "属性构成": {"无相": 100},
        }
        for index, node in enumerate(listeners)
    ]
    return fighter


def test_formation_impact_opens_result_window(services) -> None:
    combat = services.core.combat
    engine = combat._require_engine()
    prepared = combat._prepared_formation(
        CombatFormationSpec("530010", "黄品", position=0, target_policy="前排"),
        side=0,
        ordinal=0,
    )
    formation = engine.build(prepared)
    left = _fighter(
        "左",
        0,
        [_listener("事件窗口", "阵前印记", 9001), _listener("结果窗口", "阵后印记", 9002)],
    )
    right = _fighter("右", 1, [])
    context = BattleContext(random.Random(1), left, right, {}, engine=engine)
    context.left_team = [left]
    context.right_team = [right]
    context.fighter_order = {left.id: 0, right.id: 1}
    context.formations = [formation]
    formation.next_rotation = 0
    context.action_number = 1

    engine._rotate_formations(context)

    assert len(context.pending_results) == 1
    merged = context.pending_results[0]
    assert merged["事件类型"] == ("阵法冲击后",)
    records = merged["结果"]
    assert len(records) == 1
    record = records[0]
    assert record["来源"] == "左"
    assert record["目标"] == "右"
    assert record["事件类型"] == ("阵法冲击后",)
    facts = record["结果"]
    assert float(facts["实际数值"]) > 0
    assert float(facts["伤害前血气"]) > float(facts["伤害后血气"])
    assert facts["阵法名称"] == "断关扼喉阵"
    assert facts["伤害前神魂"] - facts["伤害后神魂"] == pytest.approx(facts["实际数值"])
    event = next(e for e in context.events if e.kind == "阵法冲击后")
    assert event.values["伤害后血气"] == right.health
    assert event.values["伤害后神魂"] == right.soul


    engine._drain_result_windows(context)
    assert not context.pending_results
    names = [status.name for status in left.statuses]
    assert "阵前印记" in names, names
    assert "阵后印记" in names, names
