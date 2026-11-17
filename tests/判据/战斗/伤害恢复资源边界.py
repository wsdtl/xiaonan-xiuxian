"""判据 战斗-187｜伤害恢复资源边界

域：战斗 / 资源
规则来源：恢复只增加资源；伤害转移保持原资源；真实伤害跳过格挡。
判什么：三资源及护盾满额/超额恢复不倒扣；神魂转移不误扣血气；强制格挡不能影响真实伤害。
不判什么：不判各卡数值平衡。
覆盖：见 COVERS。
反例：恢复触发负数治疗，转移神魂变成血气伤害，真实伤害被强制格挡。
"""
import random

import pytest

from game.core.combat.damage import DamageRequest
from game.core.combat.models import BattleContext, Fighter, StatusState

COVERS = ("game/core/combat/", "data/战斗/定义/事件.json")
ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    def unit(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "攻击": 100, "神识": 100, "力量": 100,
            "血气上限": 1000, "气血上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "护盾上限": 100, "防御": 0,
            "伤害加成": 100, "伤害减免": 0, "格挡减伤": 90,
            "护盾强度": 100, "护盾加成": 100, "受盾加成": 100,
        }, health=1000, spirit=1000, soul=1000)
    actor, target = unit("actor", 0), unit("target", 1)
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor], [target]
    context.rebuild_indexes()
    return engine, context, actor, target


@pytest.mark.parametrize("resource,field", [("血气", "health"), ("精神", "spirit"),
                                            ("神魂", "soul"), ("护盾", "shield")])
@pytest.mark.parametrize("initial", [950, 1000, 1200])
def test_recovery_never_removes_existing_resource(services, resource, field, initial):
    engine, context, actor, target = _scene(services)
    maximum = engine._resource_values(target, resource)[1]
    initial = initial * maximum / 1000
    setattr(target, field, initial)
    assert engine._ability_recover_resource(context, actor, target,
                                           {"资源": resource, "数值": 100}, 1)
    expected = max(initial, maximum)
    assert getattr(target, field) == expected
    events = [e for e in context.events if e.kind == "资源变化后"]
    assert len(events) == 1
    assert events[0].amount == expected - initial
    assert events[0].values["变化后数值"] == getattr(target, field)


@pytest.mark.parametrize("resource,field", [("血气", "health"), ("神魂", "soul")])
def test_transfer_preserves_damage_resource(services, resource, field):
    engine, context, actor, target = _scene(services)
    actor.statuses.append(StatusState.from_dict({"名称": "转移实验", "持续单位": "整场战斗",
        "监听": [{"能力": "监听事件", "事件": "造成伤害前", "阵营关系": "任意",
                  "每场战斗最多触发": 1, "效果": [{"能力": "转移伤害", "数值": 30,
                  "目标": {"能力": "选择目标", "范围": "自身"}}]}]}))
    engine._apply_damage(context, actor, target, 100, resource=resource,
                         can_critical=False, can_block=False)
    assert getattr(actor, field) == 970
    assert getattr(target, field) == 930
    untouched = "soul" if field == "health" else "health"
    assert getattr(actor, untouched) == getattr(target, untouched) == 1000
    events = [e for e in context.events if e.kind == "造成伤害后"]
    assert sorted(e.amount for e in events) == [30, 70]
    assert all(e.values["资源"] == resource for e in events)


def test_true_damage_ignores_forced_block(services):
    engine, context, actor, target = _scene(services)
    seen = []
    def judge(kind, chance, roll):
        seen.append(kind)
        return True
    result = engine.damage.resolve(DamageRequest(100, "真实测试", defense_rule="真实",
                                   can_critical=False, can_block=True),
                                   source=actor, target=target, rng=context.rng, judge=judge)
    assert not result.blocked
    assert "格挡" not in seen
    assert result.health_damage == 100


def _listen(holder, kind, effect):
    holder.statuses.append(StatusState.from_dict({"名称": "伤害响应实验", "持续单位": "整场战斗",
        "监听": [{"能力": "监听事件", "事件": kind, "阵营关系": "任意",
                  "每场战斗最多触发": 1, "效果": [effect]}]}))


@pytest.mark.parametrize("reduction,expected", [(80, 20), (90, 20), (-50, 150)])
def test_percent_reduction_is_independent_multiplier(services, reduction, expected):
    engine, context, actor, target = _scene(services)
    target.attributes["伤害减免"] = reduction
    result = engine._apply_damage(context, actor, target, 100, can_critical=False, can_block=False)
    assert result.health_damage == pytest.approx(expected)


def test_final_packet_can_increase_and_use_current_shield(services):
    engine, context, actor, target = _scene(services)
    _listen(actor, "造成伤害前", {"能力": "修改事件数值", "方式": "增加", "数值": 100})
    result = engine._apply_damage(context, actor, target, 100, can_critical=False, can_block=False)
    assert result.health_damage == 200
    engine, context, actor, target = _scene(services)
    _listen(actor, "造成伤害前", {"能力": "恢复资源", "资源": "护盾", "数值": 100,
        "目标": {"能力": "选择目标", "范围": "当前目标"}})
    result = engine._apply_damage(context, actor, target, 50, can_critical=False, can_block=False)
    gained = next(e.amount for e in context.events if e.kind == "获得护盾后")
    assert target.health == 1000 and target.shield == gained - 50
    assert result.shield_damage == 50 and result.health_damage == 0


@pytest.mark.parametrize("resource,field,attribute", [("血气", "health", "吸血率"),
    ("神魂", "soul", "神魂吸血率")])
def test_skill_lifesteal_excludes_shield_and_overkill(services, resource, field, attribute):
    engine, context, actor, target = _scene(services)
    setattr(actor, field, 500)
    setattr(target, field, 40)
    target.shield = 60
    actor.attributes[attribute] = 20
    actor.attributes["全能吸血率"] = 10
    engine._ability_damage(context, actor, target, {"资源": resource, "数值": 200,
        "吸血比例": 20, "能否暴击": False, "能否格挡": False}, 1)
    assert getattr(actor, field) == 520


@pytest.mark.parametrize("amount,expected", [(20, 0), (90, 40)])
def test_partial_fatal_transfer_does_not_grant_immunity(services, amount, expected):
    engine, context, actor, target = _scene(services)
    target.health = 50
    _listen(actor, "受到致命伤害", {"能力": "转移伤害", "数值": amount,
        "目标": {"能力": "选择目标", "范围": "自身"}})
    engine._apply_damage(context, actor, target, 100, can_critical=False, can_block=False)
    assert target.health == expected
    assert actor.health == 1000 - amount
    assert sum(e.kind == "死亡后" for e in context.events) == (1 if expected == 0 else 0)


def test_redirect_keeps_final_packet_without_reroll(services):
    engine, context, actor, target = _scene(services)
    ally = Fighter(id="ally", name="ally", side=1, attributes={**target.attributes, "防御": 99999},
                   health=1000, soul=1000, spirit=1000)
    context.right_team.append(ally)
    context.rebuild_indexes()
    original = engine._dispatch_event
    def dispatch(ctx, **kwargs):
        frame = original(ctx, **kwargs)
        if kwargs["kind"] == "造成伤害前":
            frame.target = ally
        return frame
    from unittest.mock import patch
    with patch.object(engine, "_dispatch_event", side_effect=dispatch):
        result = engine._apply_damage(context, actor, target, 100,
                                      can_critical=False, can_block=False)
    assert target.health == 1000 and ally.health == 900
    assert result.health_damage == 100


@pytest.mark.parametrize("resource,field", [("血气", "health"), ("神魂", "soul")])
@pytest.mark.parametrize("operation", ["consume", "set", "double"])
def test_resource_atoms_report_death_once(services, resource, field, operation):
    engine, context, actor, target = _scene(services)
    setattr(target, field, 20)
    if operation == "consume":
        assert engine._ability_consume_resource(context, actor, target,
            {"资源": resource, "数值": 20}, 1)
    elif operation == "set":
        assert engine._ability_set_resource(context, actor, target,
            {"资源": resource, "数值": 0}, 1)
    else:
        assert engine._ability_double_damage(context, actor, target, {"数值": 20}, 1)
    assert not target.alive and target.spirit == 0
    assert sum(e.kind == "死亡后" for e in context.events) == 1
    assert sum(e.kind == "击杀后" for e in context.events) == 1


@pytest.mark.parametrize("multiplier,expected", [(1, (350, 350, 200)),
    (2, (700, 700, 400)), (10, (1000, 1000, 1000))])
def test_revival_scales_all_resources_and_caps(services, multiplier, expected):
    engine, context, actor, target = _scene(services)
    engine._ability_add_status(context, actor, target, {"状态": {
        "名称": "禁疗", "控制类型": "禁疗", "剩余行动": 2}}, 1)
    target.soul = 0
    assert engine._ability_revive(context, actor, target, {"血气百分比": 35,
        "精神百分比": 20, "目标": {"能力": "选择目标", "范围": "当前目标",
        "生存状态": "死亡"}}, multiplier)
    assert (target.health, target.soul, target.spirit) == expected
    event = next(e for e in context.events if e.kind == "复活后")
    assert event.values["精神实际数值"] == expected[2]


def test_resource_transfer_ignores_healing_limits_and_reports_both_sides(services):
    engine, context, actor, target = _scene(services)
    actor.spirit = 500
    engine._ability_add_status(context, actor, actor, {"状态": {
        "名称": "禁疗", "控制类型": "禁疗", "剩余行动": 2}}, 1)
    assert engine._ability_transfer_resource(context, actor, target, {
        "来源资源": "精神", "来源目标": {"能力": "选择目标", "范围": "当前目标"},
        "接收目标": {"能力": "选择目标", "范围": "自身"}, "数值": 100}, 1)
    assert target.spirit == 900 and actor.spirit == 600
    events = [e for e in context.events if e.kind == "资源变化后"]
    assert len(events) == 2
    assert sorted(e.values["变化后数值"] for e in events) == [600, 900]
    assert all("转移资源" in e.tags for e in events)


def test_direct_changes_are_replayed_once(services):
    from game.core.combat.animation import build_animation_view
    events = []
    for before, after, tags in ((1000, 900, ["转移资源"]), (900, 400, ["设置"]),
                                (400, 500, ["恢复"])):
        events.append({"kind": "资源变化后", "turn": 1, "target": {"id": "x"},
            "tags": tags, "details": [{"label": k, "value": v} for k, v in {
                "资源": "精神", "变化前数值": before, "变化后数值": after,
                "实际数值": abs(after-before)}.items()]})
    view = build_animation_view({"events": events}, services.core.combat.report_catalog())
    resources = [e for e in view["events"] if e["type"] == "resource"]
    assert [e["after"] for e in resources] == [900, 400]


def test_fractional_transfer_preserves_exact_share(services):
    engine, context, actor, target = _scene(services)
    _listen(actor, "造成伤害前", {"能力": "转移伤害", "数值": 0.25,
        "目标": {"能力": "选择目标", "范围": "自身"}})
    engine._apply_damage(context, actor, target, 100, can_critical=False, can_block=False)
    assert actor.health == 999.75 and target.health == 900.25


@pytest.mark.parametrize("resource,field", [("血气", "health"), ("神魂", "soul")])
def test_fatal_guard_and_cancel_preserve_correct_resource(services, resource, field):
    engine, context, actor, target = _scene(services)
    setattr(target, field, 50)
    target.shield = 20
    _listen(actor, "受到致命伤害", {"能力": "抵挡致命伤害", "保留血气": 10, "保留神魂": 10})
    result = engine._apply_damage(context, actor, target, 100, resource=resource,
                                  can_critical=False, can_block=False)
    assert target.alive and getattr(target, field) == 10 and target.shield == 0
    assert result.shield_damage == 20
    assert result.health_damage + result.soul_damage == 40
    assert not any(e.kind == "死亡后" for e in context.events)
    engine, context, actor, target = _scene(services)
    target.shield = 20
    _listen(actor, "造成伤害前", {"能力": "取消事件"})
    result = engine._apply_damage(context, actor, target, 100, resource=resource,
                                  can_critical=False, can_block=False)
    assert target.health == target.soul == 1000 and target.shield == 20
    assert result.actual_damage == 0


def test_damage_stages_and_resource_landing_match(services):
    engine, context, actor, target = _scene(services)
    actor.attributes.update({"暴击伤害": 200, "伤害加成": 150, "比例穿透": 50})
    target.attributes.update({"防御": 100, "伤害减免": 80, "格挡减伤": 50})
    target.shield = 8
    result = engine.damage.resolve(DamageRequest(100, "完整流水线", can_miss=True),
        source=actor, target=target, rng=context.rng, judge=lambda *args: True)
    assert result.hit and result.critical and result.blocked
    assert result.breakdown.after_critical == 200
    assert result.breakdown.effective_defense == 50
    assert result.breakdown.after_defense == pytest.approx(200 / 1.5)
    assert result.breakdown.after_rates == pytest.approx(40)
    assert result.breakdown.after_block == pytest.approx(20)
    assert result.shield_damage == 8 and result.health_damage == pytest.approx(12)
    missed = engine.damage.resolve(DamageRequest(100, "未命中", can_miss=True),
        source=actor, target=target, rng=context.rng, judge=lambda *args: False)
    assert not missed.hit and missed.actual_damage == 0


def test_real_resource_transfer_pill_records_actual_receiver(services):
    from game.core.combat import CombatantSpec, CombatRequest, CombatReportSpec
    import asyncio
    core = services.core
    pill = core.medicine.prepared_status(core.medicine.battle("120069", "01"))
    attrs = {"力量": 20, "血气上限": 1000, "气血上限": 1000,
             "神魂上限": 1000, "精神上限": 1000, "速度": 100, "命中率": 100,
             "防御": 0, "普通攻击威力": 100}
    victim = CombatantSpec(id="receiver", name="receiver", attributes={**attrs, "速度": 1},
        health=1000, soul=1000, spirit=400, prepared_statuses=(pill,))
    attacker = CombatantSpec(id="donor", name="donor", attributes=attrs,
        health=1000, soul=1000, spirit=1000, attack_ratio=1)
    result = asyncio.run(core.combat.execute(CombatRequest((victim,), (attacker,),
        seed=9, action_limit=1, report=CombatReportSpec())))
    assert result.left_results[0].spirit == 410
    assert result.right_results[0].spirit == 990
    _, view = core.combat.build_report_view(result.report)
    changes = [e for e in view["animation"]["events"] if e["type"] == "resource"]
    assert any(e["target"] == result.left_results[0].id and e["after"] == 410 for e in changes)
    assert any(e["target"] == result.right_results[0].id and e["after"] == 990 for e in changes)


@pytest.mark.parametrize("kind", ["暴击后", "造成伤害后", "受到伤害后"])
def test_after_damage_responses_replay_after_landing(services, kind):
    engine, context, actor, target = _scene(services)
    actor.attributes.update({"暴击率": 100, "暴击伤害": 100})
    _listen(actor, kind, {"能力": "恢复资源", "资源": "血气", "数值": 50,
        "目标": {"能力": "选择目标", "范围": "当前目标"}})
    engine._apply_damage(context, actor, target, 100, can_block=False)
    events = [e for e in context.events if e.kind in ("造成伤害后", "恢复后")]
    assert [e.kind for e in events] == ["造成伤害后", "恢复后"]
    assert events[-1].values["变化后数值"] == target.health
    assert target.health > events[0].values["伤害后血气"]


def test_nested_recovery_records_parent_before_child(services):
    engine, context, actor, target = _scene(services)
    target.health = 500
    _listen(actor, "恢复后", {"能力": "恢复资源", "资源": "血气", "数值": 50,
        "目标": {"能力": "选择目标", "范围": "当前目标"}})
    engine._ability_recover_resource(context, actor, target, {"资源": "血气", "数值": 100}, 1)
    events = [e for e in context.events if e.kind == "恢复后"]
    assert len(events) == 2
    assert events[0].values["变化后数值"] < events[1].values["变化后数值"]
    assert events[1].values["变化后数值"] == target.health


def test_result_window_uses_redirected_damage_target(services):
    engine, context, actor, target = _scene(services)
    _listen(actor, "造成伤害前", {"能力": "修改事件目标",
        "目标": {"能力": "选择目标", "范围": "自身"}})
    assert engine._execute_mechanism(context, actor, target, {"能力": "造成伤害", "数值": 100,
        "能否暴击": False, "能否格挡": False}, 1)
    records = [r for batch in context.pending_results for r in batch["结果"]
               if r["能力"] == "造成伤害"]
    assert len(records) == 1 and records[0]["目标"] == actor.id
    assert actor.health < 1000 and target.health == 1000
    assert records[0]["结果"]["伤害后血气"] == actor.health


@pytest.mark.parametrize("ability", ["造成伤害", "恢复资源"])
def test_group_resource_results_keep_each_actual_target(services, ability):
    engine, context, actor, target = _scene(services)
    ally = Fighter(id="group", name="group", side=0 if ability == "恢复资源" else 1,
        attributes=dict(target.attributes), health=500, soul=1000, spirit=1000)
    team = context.left_team if ability == "恢复资源" else context.right_team
    team.append(ally)
    actor.health = 500
    context.rebuild_indexes()
    effect = {"能力": ability, "数值": 100, "资源": "血气", "目标": {
        "能力": "选择目标", "范围": "己方" if ability == "恢复资源" else "敌方", "选择全部": True}}
    if ability == "造成伤害":effect.update({"能否暴击": False, "能否格挡": False})
    assert engine._execute_mechanism(context, actor, target, effect, 1)
    records = [r for batch in context.pending_results for r in batch["结果"] if r["能力"] == ability]
    assert {r["目标"] for r in records} == {fighter.id for fighter in team}
