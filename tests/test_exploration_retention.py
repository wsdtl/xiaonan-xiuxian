"""多批次探险：阵亡者留在队伍里。"""
from __future__ import annotations

from game.core.combat.contracts import CombatGroupSpec
from game.core.exploration.service import _party_groups

_ATTRS = {
    "血气上限": 1000,
    "神魂上限": 1000,
    "精神上限": 1000,
    "攻击": 30,
    "防御": 100,
    "速度": 100,
    "命中率": 100,
    "闪避率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "暴击率": 0,
    "格挡率": 0,
    "技能威力": 100,
    "治疗加成": 100,
}


def test_party_groups_keep_dead() -> None:
    group = CombatGroupSpec(
        group_id="玩家编组:测试",
        member_ids=("player:测试", "companion:测试:500001"),
        primary_ids=("player:测试",),
    )
    result = _party_groups((group,), {"player:测试", "companion:测试:500001"})
    assert result[0].member_ids == ("player:测试", "companion:测试:500001")
    assert result[0].primary_ids == ("player:测试",)
