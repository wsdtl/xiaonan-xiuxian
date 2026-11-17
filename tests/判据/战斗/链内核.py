"""判据 战斗-125｜联锁链内核

域：战斗
规则来源：链只入链不立即结算；先发后置；响应ID小号先；同ID随机；99节封链；链尾绑定。
判什么：链内核的入链、结算、封链、链尾、同ID随机可复现。
不判什么：不判具体卡牌、伤害和战斗上下文。
覆盖：game/core/combat/response_chain.py。
反例：activate 时立刻 resolve，或结算顺序变成先发先置。
"""

import random

import pytest

from game.core.combat.response_chain import (
    MAX_CHAIN_LINKS,
    MergedResult,
    ResponseChain,
    ResponseChainError,
    RootChain,
    ResponseEntry,
    ResponseWindow,
)

COVERS = ("game/core/combat/response_chain.py",)
ALWAYS = False


def _entry(
    name: str, order: list[str], *, response_id: int = 1, owner: str = "a"
) -> ResponseEntry:
    return ResponseEntry(
        entry_id=name,
        owner_id=owner,
        response_id=response_id,
        name=name,
        resolve=lambda: order.append(name),
    )


def test_lifo_resolution() -> None:
    order: list[str] = []
    chain = ResponseChain(random.Random(7))
    for name in ("主动", "应式A", "应式B"):
        assert chain.activate(_entry(name, order))
    assert order == []
    chain.resolve()
    assert order == ["应式B", "应式A", "主动"]
    with pytest.raises(ResponseChainError):
        chain.resolve()


def test_skip_callback_reports_unavailable_link() -> None:
    order: list[str] = []
    skipped: list[str] = []
    entry = _entry("跳过", order)
    entry.available = lambda: False
    chain = ResponseChain(random.Random(4))
    assert chain.activate(entry)
    chain.resolve(on_skip=lambda link: skipped.append(link.entry.entry_id))
    assert skipped == ["跳过"]
    assert order == []


def test_response_id_order_and_same_id_reproducible() -> None:
    entries = [
        _entry("五A", [], response_id=5),
        _entry("一", [], response_id=1),
        _entry("五B", [], response_id=5),
        _entry("五C", [], response_id=5),
    ]
    first = ResponseWindow(random.Random(11)).order(entries)
    second = ResponseWindow(random.Random(11)).order(entries)
    assert [item.name for item in first] == [item.name for item in second]
    assert first[0].response_id == 1
    assert {item.name for item in first[1:]} == {"五A", "五B", "五C"}


def test_link_cap_seals() -> None:
    order: list[str] = []
    chain = ResponseChain(random.Random(3))
    for index in range(MAX_CHAIN_LINKS):
        assert chain.activate(_entry(f"链{index}", order))
    assert chain.sealed is False
    assert chain.activate(_entry("溢出", order)) is False
    assert chain.sealed is True
    chain.resolve()
    assert order[0] == "链98"
    assert order[-1] == "链0"


def test_non_responseable_tail_stops_later_links() -> None:
    order: list[str] = []
    chain = ResponseChain(random.Random(6))
    closed = _entry("不可响应", order)
    closed.can_be_responded = False
    assert chain.activate(closed)
    assert chain.activate(_entry("后继", order)) is False
    chain.resolve()
    assert order == ["不可响应"]


def test_seal_entry_stops_later_links() -> None:
    order: list[str] = []
    chain = ResponseChain(random.Random(5))
    assert chain.activate(_entry("主动", order))
    sealed = ResponseEntry(
        "极应式", "a", 9, "极应式", lambda: order.append("极应式"), seals_chain=True
    )
    assert chain.activate(sealed)
    assert chain.sealed is True
    assert chain.activate(_entry("后继", order)) is False
    chain.resolve()
    assert order == ["极应式", "主动"]


def test_chain_root_and_window_metadata() -> None:
    chain = ResponseChain(random.Random(2), root_id=7, window="事件")
    assert chain.root_id == 7
    assert chain.window == "事件"
    root = RootChain(7)
    root.add_window(chain)
    assert root.windows == [chain]


def test_link_parent_is_previous_tail() -> None:
    chain = ResponseChain(random.Random(1))
    assert chain.activate(_entry("甲", 2))
    assert chain.activate(_entry("乙", 3))
    assert [link.parent for link in chain.links] == [0, 1]
    assert chain.tail is chain.links[-1]


def test_merged_result_requires_event_key() -> None:
    with pytest.raises(ResponseChainError):
        MergedResult("", ())
    result = MergedResult("事件1", ({"能力": "造成伤害", "数值": 6},))
    assert result.event_key == "事件1"


def test_unavailable_entry_is_skipped_before_resolve() -> None:
    order: list[str] = []
    state = {"alive": True}
    chain = ResponseChain(random.Random(17))
    dead = ResponseEntry(
        "目标已死",
        "a",
        1,
        "目标已死",
        lambda: order.append("目标已死"),
        available=lambda: state["alive"],
    )
    live = _entry("仍存活", order, response_id=2)
    assert chain.activate(dead)
    assert chain.activate(live)
    state["alive"] = False
    chain.resolve()
    assert order == ["仍存活"]


def test_cancelled_tail_seals_admission_but_preserves_prior_links() -> None:
    order: list[str] = []
    chain = ResponseChain(random.Random(7))
    assert chain.activate(_entry("先前", order))
    assert chain.activate(_entry("取消的链尾", order))
    chain.tail.cancelled = True
    assert not chain.activate(_entry("不能接入", order))
    assert chain.sealed and len(chain.links) == 2
    assert chain.tail.parent == 1
    chain.resolve()
    assert order == ["先前"]


def test_cancelled_non_tail_does_not_block_live_tail_admission() -> None:
    order: list[str] = []
    chain = ResponseChain(random.Random(7))
    assert chain.activate(_entry("先前", order))
    assert chain.activate(_entry("有效链尾", order))
    chain.links[0].cancelled = True
    assert chain.activate(_entry("仍可接入", order))
    chain.resolve()
    assert order == ["仍可接入", "有效链尾"]


def test_unavailable_tail_rejects_without_spending_next_activation() -> None:
    chain = ResponseChain(random.Random(1))
    first = _entry("失效尾", [])
    first.available = lambda: False
    assert chain.activate(first)
    spent = []
    second = _entry("后继", [])
    second.on_activate = lambda: spent.append(True) or True
    assert not chain.activate(second)
    assert chain.sealed and not spent and len(chain.links) == 1


def test_refused_activation_keeps_window_open_and_cap_does_not_charge() -> None:
    chain = ResponseChain(random.Random(1), max_links=1)
    refused = _entry("名额不足", [])
    refused.on_activate = lambda: False
    assert not chain.activate(refused) and not chain.sealed
    assert chain.activate(_entry("合法", []))
    spent = []
    overflow = _entry("超限", [])
    overflow.on_activate = lambda: spent.append(True) or True
    assert not chain.activate(overflow)
    assert chain.sealed and not spent
