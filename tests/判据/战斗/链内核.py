"""判据 战斗-125｜联锁链内核

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import random


import pytest


from plugins.xiuxian.game.core.combat.derivation import DerivationPipeline, DerivationRule
from plugins.xiuxian.game.core.combat.response_chain import MAX_CHAIN_LINKS, ResponseChain, ResponseChainError, ResponseEntry


COVERS = (
    "plugins/xiuxian/game/core/combat/derivation.py",
    "plugins/xiuxian/game/core/combat/response_chain.py",
)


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


def test_derivation_skips_cycle_by_priority() -> None:
    first = DerivationRule("先到", "攻击", "暴击率", 0.5)
    second = DerivationRule("后到", "暴击率", "攻击", 0.5)
    pipeline = DerivationPipeline((first, second))
    assert pipeline.skipped_rules == (second,)
    assert pipeline.apply({"攻击": 10.0}) == {"攻击": 10.0, "暴击率": 5.0}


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
