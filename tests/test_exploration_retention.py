"""多批次探险：阵亡者留在队伍里，且只允许复活效果选中死亡目标。"""
from __future__ import annotations

import asyncio

from game.core.combat.contracts import (
    CombatBuildRef,
    CombatGroupSpec,
    CombatRequest,
    CombatantSpec,
)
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


def test_revive_card_selects_dead_ally(services) -> None:
    dead = CombatantSpec(
        id="dead-ally",
        name="死者",
        attributes=dict(_ATTRS),
        build=(),
        health=0,
        soul=0,
        spirit=0,
    )
    healer = CombatantSpec(
        id="healer",
        name="治疗者",
        attributes=dict(_ATTRS),
        build=(
            CombatBuildRef(
                "功法", "400080", instance_id="healer:400080", born_order=1
            ),
        ),
        health=1000,
        soul=1000,
        spirit=1000,
    )
    enemy = CombatantSpec(
        id="enemy",
        name="木桩",
        attributes=dict(_ATTRS),
        build=(),
        health=100000,
        soul=100000,
        spirit=100000,
    )
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                left_team=(dead, healer),
                right_team=(enemy,),
                seed=1,
                action_limit=8,
            )
        )
    )
    assert any(event.kind == "复活后" for event in result.events)
    revived = next(value for value in result.left_results if value.id == "dead-ally")
    assert revived.alive is True
    assert revived.health > 0
    assert revived.soul > 0
