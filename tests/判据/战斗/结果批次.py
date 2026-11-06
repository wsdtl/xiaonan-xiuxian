"""判据 战斗-127｜结果批次与结果窗口消费

域：战斗
规则来源：同一事件多个开窗原子合并成一个结果事件；结果窗口由链内核先发后置
判什么：顶层批次收集结果；嵌套原子不另开事件；空批次丢弃；pending_results 被消费并开窗。
不判什么：不判真实卡牌条件、具体伤害和战报。
覆盖：game/core/combat/models.py、game/core/combat/engine.py、game/core/combat/response_chain.py。
反例：每个原子各开一个事件，或结果窗口永远不消费。
"""

import random

from game.core.combat.engine import BattleEngine
from game.core.combat.models import BattleContext, Fighter
from game.core.combat.response_chain import ResponseEntry

COVERS = (
    "game/core/combat/models.py",
    "game/core/combat/engine.py",
    "game/core/combat/response_chain.py",
)
ALWAYS = False


def _context() -> BattleContext:
    return BattleContext(
        random.Random(0),
        Fighter("a", "甲", {}, 10.0, 10.0, soul=10.0),
        Fighter("b", "乙", {}, 10.0, 10.0, soul=10.0),
        {},
    )


def test_flat_batch_merges_results() -> None:
    context = _context()
    context.begin_result_batch("事件甲")
    context.record_event_kind("造成伤害后")
    context.record_atom_result({"能力": "造成伤害"})
    context.record_atom_result({"能力": "恢复资源"})
    merged = context.end_result_batch()
    assert merged is not None
    assert merged["事件"] == "事件甲"
    assert merged["事件类型"] == ("造成伤害后",)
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


class _Provider:
    def __init__(self) -> None:
        self.seen = []
        self.order = []

    def entries_for(self, context, merged):
        self.seen.append(merged)
        return (
            ResponseEntry("一", "a", 1, "先", lambda: self.order.append("先")),
            ResponseEntry("二", "b", 2, "后", lambda: self.order.append("后")),
        )


def test_drain_opens_result_window_and_lifo() -> None:
    provider = _Provider()
    engine = object.__new__(BattleEngine)
    engine._response_provider = provider
    context = _context()
    context.pending_results.append({"事件": "造成伤害", "结果": ()})
    engine._drain_result_windows(context)
    assert provider.seen == [{"事件": "造成伤害", "结果": ()}]
    assert provider.order == ["后", "先"]
    assert context.pending_results == []


def test_no_provider_discards_results() -> None:
    engine = object.__new__(BattleEngine)
    engine._response_provider = None
    context = _context()
    context.pending_results.append({"事件": "造成伤害", "结果": ()})
    engine._drain_result_windows(context)
    assert context.pending_results == []


def test_extreme_responses_run_outside_chain() -> None:
    from game.core.combat.engine import BattleEngine

    engine = object.__new__(BattleEngine)
    context = _context()
    context.rebuild_indexes()
    order: list[str] = []
    context.pending_extreme_responses.append(("a", lambda: order.append("极应对")))
    engine._resolve_extreme_responses(context)
    assert order == ["极应对"]
    assert context.pending_extreme_responses == []
    assert context.pending_results == []


def test_response_budget_resets_by_action() -> None:
    context = _context()
    context.response_limit = 2
    assert context.consume_response_budget() is True
    assert context.consume_response_budget() is True
    assert context.consume_response_budget() is False
    context.action_number = 1
    assert context.consume_response_budget() is True
