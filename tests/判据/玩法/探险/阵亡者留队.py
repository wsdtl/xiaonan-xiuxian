"""判据 玩法-001｜阵亡者留队

域：玩法/探险
规则来源：game/core/exploration/service.py 的编组入口
判什么：多批次探险时阵亡者仍留在队伍成员里，只是不再作为主参战者。
不判什么：不判探险奖励、遭遇数量与战斗结算。
覆盖：见 COVERS。
反例：阵亡者被从 member_ids 里删掉。
"""
from __future__ import annotations

from game.core.combat.contracts import CombatGroupSpec
from game.core.exploration.service import _party_groups

COVERS = (
    "game/core/exploration/",
    "game/core/combat/contracts.py",
)
ALWAYS = False

def test_party_groups_keep_dead() -> None:
    group = CombatGroupSpec(
        group_id="玩家编组:测试",
        member_ids=("player:测试", "companion:测试:500001"),
        primary_ids=("player:测试",),
    )
    result = _party_groups((group,), {"player:测试", "companion:测试:500001"})
    assert result[0].member_ids == ("player:测试", "companion:测试:500001")
    assert result[0].primary_ids == ("player:测试",)
