"""判据 战斗-154｜阵法边界

域：战斗 / 阵法
规则来源：阵法先打敌方阵基；阵基承载吸收后才溢出到修士；崩解停止后续轮转
判什么：阵基优先、承载下降、轮转周期与稳定顺序、崩解/主人死亡停转、根链与真实行动结束时点
不判什么：不判逐座平衡值
覆盖：data/物品/内容/阵法/、game/core/combat/engine.py
反例：阵法先打修士、承载不吸收、又出现阵法冲击复合原子
"""
import asyncio
import math
import random
from dataclasses import replace
from collections.abc import Mapping

from game.core.combat import CombatantSpec, CombatFormationSpec, CombatRequest
from game.core.combat.engine import BattleEngine
from game.core.combat.formation_mechanism import FormationMechanism
from game.core.combat.models import BattleContext, Fighter

COVERS = ("data/物品/内容/阵法/", "game/core/combat/engine.py",
          "game/core/combat/formation_mechanism.py", "data/战斗/规则/时序.json")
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


def test_formation_mechanism_owns_rotation() -> None:
    assert "_rotate_formations" not in BattleEngine.__dict__
    assert "_formation_detection_multiplier" not in BattleEngine.__dict__
    assert "_rotate_formations" in FormationMechanism.__dict__
    assert "_formation_detection_multiplier" in FormationMechanism.__dict__
    for name in ("build", "deploy", "result"):
        assert name not in BattleEngine.__dict__
        assert name in FormationMechanism.__dict__


def test_formation_data_has_no_compound_impact_atom(data_service) -> None:
    for formation_id, entity in data_service.entities("阵法").items():
        assert "检测" not in entity, formation_id
        assert "轮转成长" not in entity, formation_id
        rotation = entity["轮转"]
        assert rotation["检测"], formation_id
        for ability in rotation["能力"]:
            assert ability["能力"] == "双资源伤害", formation_id
            assert isinstance(ability.get("数值"), Mapping), formation_id
            assert ability["数值"].get("能力") == "计算数值", formation_id


def test_formation_targets_bases_before_fighters(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (_actor("left-order"),),
                (_actor("right-order"),),
                seed=41,
                action_limit=20,
                left_formations=(CombatFormationSpec("530001", "黄品", position=0, target_policy="前排"),),
                right_formations=(
                    CombatFormationSpec("530001", "黄品", position=0, target_policy="前排"),
                    CombatFormationSpec("530001", "黄品", position=1, target_policy="前排"),
                ),
            )
        )
    )
    right_bases = [value for value in result.formations if value.side == 1]
    assert len(right_bases) == 2
    assert any(
        value.collapsed or value.remaining_capacity < value.capacity
        for value in right_bases
    )


def _rotation_scene(services):
    combat = services.core.combat
    engine = combat._require_engine()
    left = Fighter(id="rotation-left", name="left", side=0, attributes=dict(ATTR),
                   health=100000, spirit=1000, soul=100000)
    right = Fighter(id="rotation-right", name="right", side=1, attributes=dict(ATTR),
                    health=100000, spirit=1000, soul=100000)
    context = BattleContext(random.Random(31), left, right, {}, engine=engine)
    context.left_team, context.right_team = [left], [right]
    context.rebuild_indexes()
    prepared = combat._prepared_formation(
        CombatFormationSpec("530010", "黄品", position=0, target_policy="前排"),
        side=0, ordinal=0)
    return engine, context, prepared


def test_rotation_uses_global_action_boundary_and_keeps_result_root(services):
    engine, context, prepared = _rotation_scene(services)
    formation = engine.build(prepared)
    context.formations = [formation]
    interval = math.ceil(engine._formation_base_cycle() / max(1, prepared.transmission))
    assert formation.next_rotation == interval
    context.action_progress = {context.left.id: .4, context.right.id: .8}
    with engine.root_chain(context):
        root_id = context.current_root_chain_id
        context.action_number = interval - 1
        engine._rotate_formations(context)
        assert formation.rotations == 0
        context.action_number = interval
        engine._rotate_formations(context)
        assert formation.rotations == 1 and formation.next_rotation == interval * 2
        engine._rotate_formations(context)
        assert formation.rotations == 1
        assert context.pending_results[0]["链根"] == root_id
        assert all(event.turn == interval for event in context.events)
    assert context.action_progress == {context.left.id: .4, context.right.id: .8}
    assert len(context.pending_results) == 1
    engine._drain_result_windows(context)
    assert not context.pending_results and context.current_root_chain_id == 0


def test_same_boundary_collapsed_formation_cannot_retaliate(services):
    engine, context, prepared = _rotation_scene(services)
    first = engine.build(replace(prepared, impact=100, abilities=()))
    second = engine.build(replace(prepared, side=1, capacity=1))
    context.formations = [second, first]  # 输入顺序不能改变稳定结算顺序。
    context.action_number = max(first.next_rotation, second.next_rotation)
    engine._rotate_formations(context)
    assert first.rotations == 1 and second.collapsed
    assert second.rotations == 0
    assert first.remaining_capacity == first.definition.capacity


def test_later_rotation_stops_when_owner_group_dies(services, monkeypatch):
    engine, context, prepared = _rotation_scene(services)
    context.right.combat_group_id = "right-owner"
    first = engine.build(replace(prepared, impact=100, abilities=()))
    second = engine.build(replace(prepared, side=1,
                                  owner_group="right-owner", capacity=1000000))
    original_event = context.event
    def event_with_owner_death(kind, *args, **kwargs):
        result = original_event(kind, *args, **kwargs)
        if kind == "阵法轮转后":
            context.right.health = 0  # 前座的事件响应令后座主人死亡，阵基本身仍完好。
        return result
    monkeypatch.setattr(context, "event", event_with_owner_death)
    context.formations = [second, first]
    context.action_number = max(first.next_rotation, second.next_rotation)
    engine._rotate_formations(context)
    assert not context.right.alive and second.rotations == 0
    assert second.active


def test_formation_rotation_follows_action_end_in_real_battle(services):
    result = asyncio.run(services.core.combat.execute(CombatRequest(
        (_actor("rotation-live-left"),), (_actor("rotation-live-right"),),
        seed=31, action_limit=25,
        left_formations=(CombatFormationSpec("530010", "黄品", target_policy="前排"),))))
    rotations = [(index, event) for index, event in enumerate(result.events)
                 if event.kind == "阵法轮转后"]
    assert len(rotations) == 2
    for index, event in rotations:
        earlier = [item for item in result.events[:index]
                   if item.kind == "行动结束" and item.turn == event.turn]
        assert earlier and earlier[-1].values["链根"] == event.values["链根"]
    assert [event.turn for _, event in rotations] == [12, 24]
