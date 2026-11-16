"""判据 战斗-185｜公共控制分类

域：战斗 / 控制
规则来源：用户确认的精神控制、节奏与恢复限制分类；公共规则挂既有行动规则。
判什么：精神控制真实行动、睡眠唤醒、软控与普通削弱隔离、瞬时抵抗、三资源恢复及卡面一致。
不判什么：不新增移动、阵营转化、嘲讽或角色资产。
覆盖：见 COVERS。
反例：魅惑攻击敌方、睡眠永不醒、环境减速连带使破甲接受控制抵抗。
"""
import asyncio
import json
import random
from dataclasses import replace
from pathlib import Path

import pytest

from game.core.combat import CombatantSpec, CombatRequest, render_body
from game.core.combat.models import ActionIntent, BattleContext, Fighter, StatusState

COVERS = ("game/core/combat/", "data/战斗/", "data/物品/内容/丹药/战丹/",
          "game/features/chakan_wupin/", "game/features/zhuangpei/",
          "文档/设计/道侣/", "文档/设计/战斗规则总纲.md", "data/战斗/说明.md")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _team(services):
    engine = services.core.combat._require_engine()
    def unit(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "力量": 30, "攻击": 30, "普通攻击威力": 100,
            "血气上限": 1000, "气血上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "命中率": 10000, "闪避率": 0, "防御": 0,
        }, health=1000, soul=1000, spirit=1000)
    actor, ally, enemy = unit("controlled", 0), unit("original-ally", 0), unit("enemy", 1)
    context = BattleContext(random.Random(19), actor, enemy, {}, engine=engine)
    context.left_team, context.right_team = [actor, ally], [enemy]
    context.rebuild_indexes()
    return engine, context, actor, ally, enemy


def _add(engine, context, source, receiver, kind, **parameters):
    return engine._ability_add_status(context, source, receiver, {
        "状态": {"名称": kind, "控制类型": kind, "剩余行动": 2, **parameters},
    }, 1)


@pytest.mark.parametrize("kind", ("魅惑", "混乱"))
def test_mental_control_executes_real_seeded_basic_attack(services, kind):
    histories = []
    for _ in range(2):
        engine, context, actor, ally, enemy = _team(services)
        assert _add(engine, context, enemy, actor, kind)
        engine._take_action(context, actor)
        attacks = [e for e in context.events if e.kind == "普通攻击前"]
        assert attacks and attacks[0].target_combatant_id != actor.id
        if kind == "魅惑":
            assert attacks[0].target_combatant_id == ally.id and ally.health < 1000
        histories.append([(e.kind, e.source_id, e.target_combatant_id) for e in context.events])
        assert actor.side == 0 and ally.side == 0 and enemy.side == 1
        decision = next(e for e in context.events if e.kind == "行动决策后")
        assert decision.target_combatant_id == attacks[0].target_combatant_id
    assert histories[0] == histories[1]


def test_charm_without_original_ally_skips_instead_of_attacking_enemy(services):
    engine, context, actor, ally, enemy = _team(services)
    context.left_team = [actor]
    context.rebuild_indexes()
    assert _add(engine, context, enemy, actor, "魅惑")
    engine._take_action(context, actor)
    assert any(e.kind == "行动跳过后" for e in context.events)
    assert not any(e.kind == "普通攻击前" for e in context.events)
    assert actor.statuses[0].remaining_turns == 1


@pytest.mark.parametrize("kind,blocked", (("沉默", {"技能"}), ("缴械", {"普通攻击"}),
                                          ("眩晕", {"技能", "普通攻击", "使用丹药"}),
                                          ("睡眠", {"技能", "普通攻击", "使用丹药"})))
def test_public_limits_are_loaded_from_rules(services, kind, blocked):
    engine, context, actor, ally, enemy = _team(services)
    assert _add(engine, context, enemy, actor, kind)
    assert {action for action in ("技能", "普通攻击", "使用丹药")
            if engine._action_restricted(context, actor, action)} == blocked
    assert actor.statuses[0].is_control


def test_sleep_wakes_only_on_actual_damage_and_stun_does_not(services):
    engine, context, actor, ally, enemy = _team(services)
    assert _add(engine, context, enemy, actor, "睡眠")
    engine._apply_damage(context, enemy, actor, 0, can_critical=False, can_block=False)
    assert actor.statuses
    assert _add(engine, context, enemy, actor, "眩晕")
    engine._apply_damage(context, enemy, actor, 5, can_critical=False, can_block=False)
    assert [s.control_type for s in actor.statuses] == ["眩晕"]
    assert any(e.kind == "移除状态后" and e.values.get("原因") == "受伤解除"
               for e in context.events)


def test_damage_callback_can_apply_new_sleep_after_waking_old_sleep(services):
    engine, context, actor, ally, enemy = _team(services)
    actor.statuses.append(StatusState.from_dict({
        "名称": "伤后再睡核对", "持续单位": "整场战斗", "监听": [{
            "能力": "监听事件", "事件": "受到伤害后", "观察角色": "承受者",
            "每场战斗最多触发": 1, "效果": [{
                "能力": "添加状态", "状态": {
                    "名称": "睡眠", "控制类型": "睡眠", "剩余行动": 2,
                }, "目标": {"能力": "选择目标", "范围": "自身"},
            }],
        }],
    }))
    assert _add(engine, context, enemy, actor, "睡眠")
    engine._apply_damage(context, enemy, actor, 5, can_critical=False, can_block=False)
    sleepers = [s for s in actor.statuses if s.control_type == "睡眠"]
    assert len(sleepers) == 1 and sleepers[0].remaining_turns == 2
    assert sum(e.kind == "移除状态后" and e.values.get("原因") == "受伤解除"
               for e in context.events) == 1


def test_environment_slow_resistance_leaves_other_debuff_intact(services):
    engine, context, actor, ally, enemy = _team(services)
    actor.attributes["控制抵抗率"] = 100
    path = ROOT / "data/战斗/内容/战场环境/610002-冰谷.json"
    effect = json.loads(path.read_text(encoding="utf-8"))["阶段"][0]["入阶能力"][0]
    # Test this environment's split effects against only actor, avoiding other targets' random rolls.
    for part in effect["效果"]:
        engine._execute_mechanism(context, enemy, actor,
                                  {**part, "目标": {"能力": "选择目标", "范围": "当前目标"}}, 1)
    assert not any(s.control_type == "减速" for s in actor.statuses)
    assert any(s.percentage_modifiers.get("闪避率") == -1 for s in actor.statuses)


def test_public_controls_share_stacking_and_cleansing_across_builds(services):
    engine, context, actor, ally, enemy = _team(services)
    context.current_build_instance = "first"
    assert _add(engine, context, enemy, actor, "减速", 属性={"速度": -3})
    context.current_build_instance = "second"
    assert _add(engine, context, ally, actor, "减速", 属性={"速度": -8}, 剩余行动=4)
    assert len(actor.statuses) == 1
    assert actor.statuses[0].modifiers["速度"] == -8
    assert actor.statuses[0].remaining_turns == 4
    assert engine._ability_remove_status(context, ally, actor, {
        "状态": {"能力": "选择状态", "名称": "减速"},
    }, 1)
    assert not actor.statuses


def test_instant_controls_share_resistance_and_tenacity(services):
    engine, context, actor, ally, enemy = _team(services)
    actor.attributes["控制抵抗率"] = 100
    push = {"数值": 20, "方式": "增加", "控制类型": "推条"}
    assert not engine._ability_modify_action_progress(context, enemy, actor, push, 1)
    context.action_intent = ActionIntent(actor.id, "普通攻击", enemy.id)
    interrupt = {"字段": "取消", "控制类型": "打断"}
    assert not engine._ability_modify_intent(context, enemy, actor, interrupt, 1)
    assert not context.action_intent.cancelled
    actor.attributes.update({"控制抵抗率": 0, "韧性": 50})
    assert engine._ability_modify_action_progress(context, enemy, actor, push, 1)
    assert context.action_delay[actor.id] == pytest.approx(0.1)
    assert engine._ability_modify_intent(context, enemy, actor, interrupt, 1)
    assert context.action_intent.cancelled


def test_anti_healing_limits_three_resources_but_not_shields(services):
    engine, context, actor, ally, enemy = _team(services)
    actor.health = actor.soul = actor.spirit = 500
    assert _add(engine, context, enemy, actor, "减疗", 百分比属性={"受疗加成": -50})
    assert not engine._action_restricted(context, actor, "技能")
    recover = {"资源": "血气", "数值": 100}
    assert engine._ability_recover_resource(context, ally, actor, recover, 1)
    assert 500 < actor.health < 600
    before = actor.health
    assert _add(engine, context, enemy, actor, "禁疗")
    assert not engine._ability_recover_resource(context, ally, actor, recover, 1)
    assert actor.health == before
    for resource in ("精神", "神魂"):
        assert not engine._ability_recover_resource(context, ally, actor,
                                                   {"资源": resource, "数值": 100}, 1)
    assert actor.spirit == actor.soul == 500
    actor.attributes["护盾上限"] = 1000
    assert engine._ability_recover_resource(context, ally, actor,
                                           {"资源": "护盾", "数值": 100}, 1)
    assert actor.shield > 0
    actor.health = actor.soul = 0
    assert engine._ability_revive(context, ally, actor, {
        "血气百分比": 10, "精神百分比": 20,
        "目标": {"能力": "选择目标", "范围": "当前目标", "生存状态": "死亡"},
    }, 1)
    assert actor.alive and actor.health == actor.soul == 100 and actor.spirit == 200


def test_public_control_in_initial_snapshot_has_real_action_limits(services):
    actor = CombatantSpec(id="initial-controlled", name="初始受控者", attributes={
        "力量": 30, "血气上限": 1000, "神魂上限": 1000,
        "精神上限": 1000, "速度": 1000,
    }, health=1000, soul=1000, spirit=1000, statuses=({
        "名称": "眩晕", "控制类型": "眩晕", "剩余行动": 1,
    },))
    enemy = replace(actor, id="initial-enemy", name="敌人", statuses=(),
                    attributes={**actor.attributes, "速度": 1})
    result = asyncio.run(services.core.combat.execute(
        CombatRequest((actor,), (enemy,), seed=19, action_limit=1)))
    assert any(e.kind == "行动跳过后" and e.source_id == actor.id for e in result.events)
    assert not any(e.kind == "普通攻击前" for e in result.events)


def test_rendered_control_and_action_gauge_match_runtime_rules(services):
    engine = services.core.combat._require_engine()
    rules = engine.catalog.action_rules["公共控制"]
    for cid, kind in (("401601", "魅惑"), ("402202", "睡眠"), ("402303", "混乱")):
        data = services.core.data.entity("功法", cid)
        lines, unknown = render_body(data, rules)
        assert not unknown
        assert any(rules[kind]["说明"] in line for line in lines)
    from game.core.combat.card_text import CardText
    renderer = CardText({})
    assert "提前" in renderer._ability_change_action_gauge({"方式": "减少", "数值": 10})
    assert "延后" in renderer._ability_change_action_gauge({"方式": "增加", "数值": 10})
