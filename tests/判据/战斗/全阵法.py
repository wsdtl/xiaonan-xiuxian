"""判据 战斗-153｜全阵法遍历

域：战斗 / 阵法
规则来源：54 座阵法都必须能进入真实战斗并完成轮转
判什么：每座阵法单独入战，轮转至少一次，结果可观察，不崩溃
不判什么：不判逐座平衡值
覆盖：data/物品/内容/阵法/、game/core/combat/engine.py
反例：某座阵法数据无法装配，或轮转不触发
"""
import asyncio
from collections.abc import Mapping

from game.core.combat import CombatantSpec, CombatFormationSpec, CombatRequest

COVERS = ("data/物品/内容/阵法/", "game/core/combat/engine.py")
ALWAYS = False
ATTR = {
    "力量": 10,
    "气血上限": 100000,
    "血气上限": 100000,
    "神魂上限": 100000,
    "精神上限": 1000,
    "防御": 10,
    "速度": 10,
    "命中率": 100,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def _actor(combatant_id: str) -> CombatantSpec:
    return CombatantSpec(
        id=combatant_id,
        name=combatant_id,
        attributes=ATTR,
        level=10,
        health=100000,
        spirit=1000,
        soul=100000,
    )


def test_every_formation_rotates(data_service, services) -> None:
    formation_ids = sorted(data_service.entities("阵法"))
    assert len(formation_ids) == 54
    for formation_id in formation_ids:
        entity = data_service.entity("阵法", formation_id)
        rotation = entity["轮转"]
        assert rotation["检测"], formation_id
        assert rotation["能力"], formation_id
        assert any(
            ability.get("能力") == "双资源伤害"
            and isinstance(ability.get("数值"), Mapping)
            for ability in rotation["能力"]
        ), formation_id
        result = asyncio.run(
            services.core.combat.execute(
                CombatRequest(
                    (_actor(f"left-{formation_id}"),),
                    (_actor(f"right-{formation_id}"),),
                    seed=13,
                    action_limit=20,
                    left_formations=(
                        CombatFormationSpec(formation_id, "黄品", position=0, target_policy="前排"),
                    ),
                )
            )
        )
        assert result.formations, formation_id
        assert result.formations[0].rotations >= 1, formation_id
        impacts = [event for event in result.events if event.kind == "阵法冲击后"]
        assert impacts, formation_id
        for event in impacts:
            assert float(event.values.get("检测倍率") or 0) > 0, formation_id
