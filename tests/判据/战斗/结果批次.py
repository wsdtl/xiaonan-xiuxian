"""判据 战斗-127｜结果批次

域：战斗
规则来源：同一事件多个开窗原子合并成一个结果事件
判什么：顶层批次收集结果；嵌套原子不另开事件；空批次丢弃。
不判什么：不判链结算、响应ID和具体伤害。
覆盖：game/core/combat/models.py。
反例：每个原子各开一个事件，或空结果也生成合并事件。
"""

import random

from game.core.combat.models import BattleContext, Fighter

COVERS = ("game/core/combat/models.py",)
ALWAYS = False


def _context() -> BattleContext:
    return BattleContext(
        random.Random(0),
        Fighter("a", "甲", {}, 10.0, 10.0),
        Fighter("b", "乙", {}, 10.0, 10.0),
        {},
    )


def test_flat_batch_merges_results() -> None:
    context = _context()
    context.begin_result_batch("事件甲")
    context.record_atom_result({"能力": "造成伤害"})
    context.record_atom_result({"能力": "恢复资源"})
    merged = context.end_result_batch()
    assert merged is not None
    assert merged["事件"] == "事件甲"
    assert [item["能力"] for item in merged["结果"]] == ["造成伤害", "恢复资源"]


def test_nested_batch_does_not_open_new_event() -> None:
    context = _context()
    context.begin_result_batch("事件甲")
    context.record_atom_result({"能力": "造成伤害"})
    context.begin_result_batch("嵌套")
    context.record_atom_result({"能力": "添加状态"})
    assert context.end_result_batch() is None
    merged = context.end_result_batch()
    assert merged is not None
    assert merged["事件"] == "事件甲"
    assert len(merged["结果"]) == 2
    assert context.end_result_batch() is None
