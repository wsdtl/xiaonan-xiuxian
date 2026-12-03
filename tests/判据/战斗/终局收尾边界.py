"""判据 战斗-192｜终局收尾边界

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio
import json


from dataclasses import replace


import pytest

from plugins.xiuxian.game.core.combat.contracts import CombatFormationSpec, CombatGroupSpec


from plugins.xiuxian.game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest, CombatReportSpec, CombatStatusSpec


COVERS = ('plugins/xiuxian/game/core/combat/', 'plugins/xiuxian/game/core/injury/')


ALWAYS = False


def _unit(uid, **kwargs):
    values = dict(id=uid, name=uid, attributes={
        "力量": 0, "血气上限": 1000, "精神上限": 1000,
        "神魂上限": 1000, "速度": 100, "防御": 0, "闪避率": 0,
        "命中率": 10000, "暴击率": 0,
    }, health=1000, spirit=1000, soul=1000)
    values.update(kwargs)
    return CombatantSpec(**values)


def _run(core, left, right, limit=3, **kwargs):
    return asyncio.run(core.combat.execute(CombatRequest(
        tuple(left), tuple(right), seed=19, action_limit=limit,
        report=CombatReportSpec(), **kwargs)))


@pytest.mark.parametrize("health,soul", [(0,1000),(1000,0)])
def test_initial_dead_side_does_not_take_action(services, health, soul):
    result = _run(services.core, [_unit("zero-left", health=health, soul=soul)], [_unit("zero-right")])
    assert sum(e.kind == "战斗结束" for e in result.events) == 1


@pytest.mark.parametrize(("resource", "settled", "winner"), [(0.004, 0, None), (0.005, 0.01, "left")])
def test_fractional_life_settles_before_winner(services, resource, settled, winner):
    left = _unit("survivor", health=resource, soul=resource)
    right = _unit("fallen", health=0)
    result = _run(services.core, [left], [right])
    assert result.winner_side == winner
    assert result.left.alive == bool(settled)
    assert result.left.health == result.left.soul == settled
    animation = services.core.combat.build_report_animation(result.report)
    survivor = next(unit for unit in animation["units"] if unit["id"] == left.id)
    assert survivor["alive"] == bool(settled)
    assert survivor["start"]["health"] == settled


def test_both_dead_and_action_limit_are_draws(services):
    core = services.core
    dead = _run(core, [_unit("dead-left", health=0)], [_unit("dead-right", soul=0)])
    result = _run(core, [_unit("limit-left")], [_unit("limit-right")], limit=3)
    assert sum(e.kind == "行动结束" for e in result.events) == 3
    assert result.events[-1].kind == "战斗结束"
    from plugins.xiuxian.game.core.injury import InjuryState
    left = _unit("injury-left")
    left = replace(left, attributes={**left.attributes, "力量": 1})
    right = replace(left, id="injury-right", name="injury-right")
    request = CombatRequest((left,), (right,), seed=17, action_limit=16)
    full = asyncio.run(core.combat.execute(request))
    reported = asyncio.run(core.combat.execute(replace(
        request, report=CombatReportSpec(),
        required_event_kinds=core.injury.settlement_event_kinds(),
    )))
    def injury_ids(outcome):
        evolution = core.injury.evolve(
            InjuryState("audit", "player", (), 0), realm_id="510005",
            combatant_result=outcome.left, events=outcome.events,
            enemy_ids=(right.id,), battle_id="audit-battle",
        )
        return tuple(entry.injury_id for entry in evolution.state.entries)
    assert full.left == reported.left and full.right == reported.right
    assert injury_ids(full) == injury_ids(reported) == ("650054",)
    assert any(event.kind == "受到伤害后" for event in reported.events)
    assert not any(event["kind"] == "受到伤害后" for event in reported.report["events"])


def _killer():
    actor = _unit("killer")
    return replace(actor, attributes={**actor.attributes, "力量": 100000, "速度": 300},
                   tactic=({"行动": "普通攻击", "目标": {"能力": "选择目标", "范围": "敌方",
                            "排序": ["血气比例从低到高"], "数量": 1}},))


def test_real_revival_prevents_final_kill_from_ending_side(services):
    core = services.core
    pill = core.medicine.prepared_status(core.medicine.battle("120023", "01"))
    support = _unit("support", counts_for_victory=False, prepared_statuses=(pill,))
    result = _run(core, [_killer()], [_unit("victim", health=1), support], limit=1)
    revived = result.right_results[0]
    assert revived.alive and revived.health == 350 and revived.soul == 350
    kinds = [event.kind for event in result.events]
    assert kinds.index("死亡后") < kinds.index("复活后") < kinds.index("战斗结束")
    assert not any(e.kind == "击杀后" and e.target_combatant_id == revived.id for e in result.events)



def test_shield_report_and_replay_use_settled_capacity(services):
    core = services.core
    target = _unit("shielded", shield=6000)
    target = replace(target, attributes={**target.attributes, "护盾上限": 600})
    result = _run(core, [_killer()], [target], limit=1)
    participants = {row["id"]: row for row in result.report["participants"]}
    assert not any(row["id"] == "shield" for row in participants["killer"]["resources"])
    shielded = participants["shielded"]
    shield = next(row for row in shielded["resources"] if row["id"] == "shield")
    assert shield["maximum"] == result.right.shield_max == 5000
    assert shield["current"] == result.right.shield == 0

    animation = core.combat.build_report_animation(result.report)
    units = {unit["id"]: unit for unit in animation["units"]}
    assert units["killer"]["max"]["shield"] == 0
    assert units["shielded"]["start"]["shield"] == 5000
    assert units["shielded"]["max"]["shield"] == 5000
    assert any(event.get("shield_absorbed") == 5000 for event in animation["events"])


@pytest.mark.parametrize("strength", [0, 100])
def test_shield_granted_during_battle_is_replayed(services, strength):
    core = services.core
    target = _unit("shielded", build=(CombatBuildRef("功法", "403102"),))
    target = replace(target, attributes={**target.attributes, "护盾加成": strength})
    attacker = _unit("attacker")
    attacker = replace(attacker, attributes={**attacker.attributes, "力量": 60})
    result = _run(core, [attacker], [target], limit=12)
    animation = core.combat.build_report_animation(result.report)
    shielded = next(unit for unit in animation["units"] if unit["id"] == target.id)
    assert shielded["start"]["shield"] == 0
    events = animation["events"]
    if not strength:
        assert result.right.shield == 0
        assert any(
            event.kind == "资源变化后" and event.values.get("资源") == "护盾"
            and event.amount == 0 for event in result.events
        )
        assert shielded["max"]["shield"] == 0
        assert not any(event["type"] == "shield" for event in events)
        return
    assert shielded["max"]["shield"] == 2000
    gained = next(i for i, event in enumerate(events) if event["type"] == "shield")
    assert any(event.get("shield_absorbed", 0) > 0 for event in events[gained + 1:])


def test_effective_speed_breaks_ties_at_the_action_speed_floor(services):
    left, right = _unit("left"), _unit("right")
    left = replace(left, attributes={**left.attributes, "速度": 1})
    right = replace(right, attributes={**right.attributes, "速度": 24})
    result = _run(services.core, [left], [right], limit=1)
    assert result.left.attributes["速度"] == result.right.attributes["速度"] == 25
    assert next(event.source_id for event in result.events if event.kind == "行动开始") == left.id


@pytest.mark.parametrize(("base_speed", "bonus", "expected"), [
    (1, 0, 25), (24, 0, 25), (900, 0, 300), (100, 23.5, 123.5),
])
def test_report_speed_uses_effective_battle_speed(services, base_speed, bonus, expected):
    actor = _unit("speed-probe")
    status = CombatStatusSpec("测试速度", "正面", 10, "整场战斗", modifiers=(("速度", bonus),))
    actor = replace(actor, attributes={**actor.attributes, "速度": base_speed}, prepared_statuses=(status,))
    result = _run(services.core, [actor], [_unit("opponent")], limit=1)
    participant = next(row for row in result.report["participants"] if row["id"] == actor.id)
    speed = next(row for row in participant["attributes"] if row["key"] == "速度")
    assert speed["value"] == result.left.effective_speed == expected


def test_report_replays_settled_opening_resources_and_capacity_expiry(services):
    core = services.core
    cap = CombatStatusSpec(
        "临时扩盾", "正面", 1, "状态承受者行动", modifiers=(("护盾上限", 100), ("血气上限", 100), ("神魂上限", 200), ("精神上限", 300)),
    )
    shielded = _unit("shielded", health=1750, soul=1400, spirit=1300,
                     shield=2800, prepared_statuses=(cap,))
    result = _run(core, [shielded], [_unit("opponent")], limit=1)
    animation = core.combat.build_report_animation(json.loads(json.dumps(result.report)))
    unit = next(row for row in animation["units"] if row["id"] == shielded.id)
    assert unit["start"] == {"health": 1000, "soul": 1000, "spirit": 1000, "shield": 2800}
    assert unit["max"] == {"health": 1100, "soul": 1200, "spirit": 1300, "shield": 3300}
    expiry = next(
        event for event in animation["events"]
        if event.get("target") == shielded.id and event["type"] == "status_remove"
    )
    for resource in ("health", "soul", "spirit", "shield"):
        field = f"{resource}_max"
        assert expiry[field] == getattr(result.left, field)
    assert {key: expiry[key] for key in ("health_max", "soul_max", "spirit_max", "shield_max")} == {
        "health_max": 1000, "soul_max": 1000, "spirit_max": 1000, "shield_max": 2000,
    }


def test_report_keeps_settled_cent_damage_in_replay(services):
    core = services.core
    target = _unit("target", health=0.005, shield=0.005)
    result = _run(core, [_killer()], [target], limit=1)
    animation = core.combat.build_report_animation(json.loads(json.dumps(result.report)))
    damage = next(event for event in animation["events"] if event["type"] == "damage")
    hit = next(event for event in result.report["events"] if event["kind"] == "造成伤害后")
    assert hit["amount"] == 0.02
    assert damage["value"] == damage["shield_absorbed"] == 0.01
    assert damage["before"] == 0.01 and damage["after"] == 0


@pytest.mark.parametrize(("maximum", "transferred"), [(100, 10), (10, 5)])
def test_spirit_transfer_pill_matches_loss_to_gain(services, maximum, transferred):
    core = services.core
    attacker = _unit("attacker", spirit=50)
    attacker = replace(attacker, attributes={**attacker.attributes, "力量": 30})
    pill = core.medicine.prepared_status(core.medicine.battle("120069", "01"))
    receiver = _unit("receiver", spirit=maximum / 2, prepared_statuses=(pill,))
    receiver = replace(receiver, attributes={**receiver.attributes, "精神上限": maximum, "速度": 25})
    result = _run(core, [attacker], [receiver], limit=1)

    assert result.left.spirit == 50 - transferred
    assert result.right.spirit == maximum / 2 + transferred
    deltas = [event.amount for event in result.events if "转移资源" in event.tags]
    assert deltas == [-transferred, transferred]


@pytest.mark.parametrize("owner_first", [False, True])
def test_owned_formation_replays_same_template_impact_by_instance(services, owner_first):
    core = services.core
    lead = _unit("lead", combat_group_id="lead-group")
    owner = _unit("owner", combat_group_id="owner-group")
    foe = _unit("foe")
    team = [owner, lead] if owner_first else [lead, owner]
    result = _run(
        core, team, [foe], limit=48,
        left_groups=(
            CombatGroupSpec("lead-group", ("lead",), ("lead",)),
            CombatGroupSpec("owner-group", ("owner",), ("owner",)),
        ),
        left_formations=(CombatFormationSpec("530003", owner_group="owner-group"),),
        right_formations=(CombatFormationSpec("530003"),),
    )

    left, right = result.formations
    assert left.formation_id == right.formation_id == "530003"
    assert left.instance_id != right.instance_id
    owned = [event for event in result.events if event.values.get("阵法编号") == left.instance_id]
    assert {"阵法展开", "阵法冲击后", "阵法轮转后"} <= {event.kind for event in owned}
    assert all(event.source_id == owner.id for event in owned)

    animation = core.combat.build_report_animation(json.loads(json.dumps(result.report)))
    events = animation["events"]
    hits = [event for event in events if event["type"] == "formation_impact" and event["hit_formation"]]
    assert hits[0]["target"] == f"formation:{right.instance_id}"
    assert hits[0]["before"] == right.capacity
    assert hits[0]["after"] == pytest.approx(right.capacity - hits[0]["value"])
    for formation in (left, right):
        ref = f"formation:{formation.instance_id}"
        assert [event["rotation"] for event in events
                if event["type"] == "formation_turn" and event["formation"] == ref] == list(
                    range(1, formation.rotations + 1)
                )
        assert [event for event in hits if event["target"] == ref][-1]["after"] == pytest.approx(
            formation.remaining_capacity
        )
