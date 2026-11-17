"""判据 战斗-191｜行动时序边界

域：战斗 / 行动时序与周期
规则来源：线性行动条、事务失败恢复代价现场；行动撤销不回退行动序。
判什么：拉推条、同刻稳定排序、复活清条、代价与事务回滚；冷却版本与持有者周期、伤势扣时。
不判什么：不以合成场景证明玩法平衡或所有随机战斗。
覆盖：见 COVERS。
反例：失败事务恢复进度却留下推条债，下一次行动被额外延后。
"""
import random

import pytest

from game.core.combat.models import BattleContext, Fighter

COVERS = ("game/core/combat/",)
ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    attrs = {"血气上限": 1000, "神魂上限": 1000, "精神上限": 1000, "速度": 100}
    actor = Fighter(id="timeline-a", name="timeline-a", side=0, attributes=dict(attrs),
        health=1000, spirit=1000, soul=1000)
    target = Fighter(id="timeline-b", name="timeline-b", side=1, attributes=dict(attrs),
        health=1000, spirit=1000, soul=1000)
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor], [target]
    context.rebuild_indexes()
    context.action_progress = {actor.id: .4, target.id: .3}
    return engine, context, actor, target


@pytest.mark.parametrize("existing_delay", [0, .25])
def test_failed_transaction_restores_progress_and_action_delay(services, existing_delay):
    engine, context, actor, target = _scene(services)
    context.action_delay[actor.id] = existing_delay
    before_progress = dict(context.action_progress)
    before_delay = dict(context.action_delay)
    # 无死亡目标的复活使事务失败，前面的推条必须连同行动条一起回滚。
    assert not engine._execute_mechanism(context, actor, target, {
        "能力": "事务执行", "效果": [
            {"能力": "修改行动条", "方式": "增加", "数值": 50, "目标": "自身"},
            {"能力": "复活", "目标": {"能力": "选择目标", "范围": "己方", "生存状态": "死亡"}},
        ]})
    assert context.action_progress == before_progress
    assert context.action_delay == before_delay
    assert not context.event_stack and context.ability_depth == 0


@pytest.mark.parametrize("progress,delay,amount,expected_progress,expected_delay", [
    (.6, 0, 20, .8, 0), (.95, 0, 20, 1, 0), (1, 0, 20, 1, 0),
    (.4, .3, 20, .4, .1), (.4, .1, 30, .6, 0), (0, 0, 100, 1, 0)])
def test_pull_advances_progress_after_paying_delay_and_discards_overflow(services,
        progress, delay, amount, expected_progress, expected_delay):
    engine, context, actor, target = _scene(services)
    context.action_progress[actor.id] = progress
    context.action_delay[actor.id] = delay
    engine._execute_mechanism(context, actor, actor,
        {"能力": "修改行动条", "方式": "减少", "数值": amount, "目标": "自身"})
    assert context.action_progress[actor.id] == pytest.approx(expected_progress)
    assert context.action_delay[actor.id] == pytest.approx(expected_delay)
    assert all(value >= 0 for value in context.action_delay.values())
    event = next(e for e in context.events if e.kind == "行动条变化后")
    actual = expected_progress - progress + delay - expected_delay
    assert event.amount == pytest.approx(actual * 100)


def test_push_delays_already_ready_actor(services):
    engine, context, actor, target = _scene(services)
    context.action_progress = {actor.id: 1, target.id: .9}
    engine._execute_mechanism(context, target, actor,
        {"能力": "修改行动条", "方式": "增加", "数值": 50, "目标": "当前目标"})
    assert engine._next_actor(context) is target
    assert context.action_delay[actor.id] == pytest.approx(.4)
    assert context.action_progress[actor.id] == 1


def test_equal_readiness_is_stable_and_does_not_consume_rng(services):
    engine, context, actor, target = _scene(services)
    context.action_progress = {actor.id: 0, target.id: 0}
    before = context.rng.getstate()
    assert engine._next_actor(context) is actor
    assert context.rng.getstate() == before
    assert engine._next_actor(context) is target


def test_speed_change_preserves_accumulated_progress(services):
    engine, context, actor, target = _scene(services)
    context.action_progress = {actor.id: 0, target.id: .4}
    actor.attributes["速度"] = 200
    assert engine._next_actor(context) is actor
    assert context.action_progress[target.id] == pytest.approx(.9)
    actor.attributes["速度"] = 25
    assert engine._next_actor(context) is target
    assert context.action_progress[actor.id] == pytest.approx(.025)


def test_revive_clears_progress_and_delay_before_revive_listeners(services):
    engine, context, actor, target = _scene(services)
    context.action_progress[actor.id] = .8
    context.action_delay[actor.id] = .3
    actor.health = 0
    engine._advance_timeline(context, 2)
    assert context.action_progress[actor.id] == .8 and context.action_delay[actor.id] == .3
    actor.passives = [{"节点": {"能力": "监听事件", "事件": "复活后", "观察角色": "承受者",
        "每次全场主行动最多触发": 1,
        "效果": [{"能力": "修改行动条", "方式": "减少", "数值": 20, "目标": "自身"}]},
        "监听键": "revive-pull", "来源类别": "器律"}]
    assert engine._execute_mechanism(context, target, actor,
        {"能力": "复活", "目标": {"能力": "选择目标", "范围": "当前目标", "生存状态": "死亡"}})
    assert context.action_progress[actor.id] == pytest.approx(.2)
    assert context.action_delay[actor.id] == 0


def test_action_bar_cost_spends_progress_instead_of_granting_pull(services):
    engine, context, actor, target = _scene(services)
    context.action_progress[actor.id] = .5
    assert engine._ability_pay_cost(context, actor, actor,
        {"代价类型": "行动条", "数值": 20, "目标": "自身"}, 1)
    assert context.action_progress[actor.id] == pytest.approx(.3)
    assert not engine._ability_pay_cost(context, actor, actor,
        {"代价类型": "行动条", "数值": 40, "目标": "自身"}, 1)
    assert context.action_progress[actor.id] == pytest.approx(.3)


def _trigger_on_start(actor, skill):
    actor.passives = [{"节点": {"能力": "监听事件", "事件": "行动开始",
        "响应ID": 100, "响应方式": "事件窗口", "每次全场主行动最多触发": 1,
        "效果": [{"能力": "触发技能", "技能": {"能力": "选择技能", "范围": "指定技能", "名称": skill.key},
                  "目标": "自身"}]}, "监听键": "early-trigger", "来源类别": "真意"}]


def test_skill_started_at_action_start_keeps_full_cooldown(services):
    from game.core.combat.models import Skill
    engine, context, actor, target = _scene(services)
    skill = Skill("early", "early", cooldown_actions=3,
        effects=({"能力": "恢复资源", "资源": "精神", "数值": 1, "目标": "自身"},))
    actor.skills = [skill]
    _trigger_on_start(actor, skill)
    engine._take_action(context, actor)
    assert skill.uses == 1 and actor.cooldowns[skill.key] == 3
    actor.passives = []
    context.mark_listener_index_dirty()
    context.turn_number += 1
    context.action_number += 1
    engine._take_action(context, actor)
    assert actor.cooldowns[skill.key] == 2


def test_cooldown_rewritten_to_same_value_during_start_is_not_ticked(services):
    from game.core.combat.models import Skill
    engine, context, actor, target = _scene(services)
    skill = Skill("same", "same", effects=({"能力": "恢复资源", "资源": "精神", "数值": 1, "目标": "自身"},))
    actor.skills = [skill]
    actor.cooldowns[skill.key] = 3
    actor.passives = [{"节点": {"能力": "监听事件", "事件": "行动开始",
        "每次全场主行动最多触发": 1, "效果": [{"能力": "修改技能冷却", "方式": "设置", "数值": 3,
            "技能": {"能力": "选择技能", "范围": "指定技能", "名称": skill.key}, "目标": "自身"}]},
        "监听键": "rewrite-cd", "来源类别": "器律"}]
    engine._take_action(context, actor)
    assert actor.cooldowns[skill.key] == 3 and skill.uses == 0


def test_cooldown_callback_rewriting_later_skill_does_not_get_extra_tick(services):
    from game.core.combat.models import Skill
    engine, context, actor, target = _scene(services)
    actor.skills = [Skill("first", "first"), Skill("later", "later")]
    actor.cooldowns = {"first": 2, "later": 3}
    actor.passives = [{"节点": {"能力": "监听事件", "事件": "技能冷却变化后",
        "每次全场主行动最多触发": 1, "效果": [{"能力": "修改技能冷却", "方式": "设置", "数值": 3,
            "技能": {"能力": "选择技能", "范围": "指定技能", "名称": "later"}, "目标": "自身"}]},
        "监听键": "later-cd", "来源类别": "器律"}]
    engine._tick_cooldowns(context, actor)
    assert actor.cooldowns == {"first": 1, "later": 3}


def test_injury_lifetime_advances_only_on_holder_action_without_resource_ticks(services):
    from game.core.combat.models import RuntimeInjury
    engine, context, actor, target = _scene(services)
    timed = RuntimeInjury("外来伤势", "负面", "状态承受者行动", 3,
                          modifiers={"速度": -10})
    permanent = RuntimeInjury("自生伤势", "负面", "整场战斗", 0,
                              modifiers={"速度": -5})
    actor.injuries = [timed, permanent]
    assert actor.value("速度") == 85
    engine._advance_lifecycles(context, target)
    assert timed.remaining_actions == 3
    for expected in (2, 1):
        engine._advance_lifecycles(context, actor)
        assert timed.remaining_actions == expected and actor.value("速度") == 85
    engine._advance_lifecycles(context, actor)
    assert actor.injuries == [permanent] and actor.value("速度") == 95
    assert (actor.health, actor.spirit, actor.soul) == (1000, 1000, 1000)


def test_periodic_listener_and_expiry_use_holder_action_even_when_stunned(services):
    from game.core.combat.models import StatusState
    engine, context, actor, target = _scene(services)
    actor.health = 500
    actor.statuses = [StatusState.from_dict({"名称": "周期恢复", "类别": "正面",
        "剩余行动": 2, "监听": [{"能力": "监听事件", "事件": "行动开始",
            "每次全场主行动最多触发": 1,
            "效果": [{"能力": "恢复资源", "资源": "血气", "数值": 10,
                    "属性构成": {}, "目标": "自身"}]}]})]
    assert engine._execute_mechanism(context, actor, actor, {
        "能力": "添加状态", "目标": "自身", "状态": {
            "名称": "眩晕", "控制类型": "眩晕", "是否控制": True,
            "类别": "负面", "剩余行动": 1}})
    engine._take_action(context, target)
    assert actor.health == 500 and actor.statuses[0].remaining_turns == 2
    context.action_number += 1
    context.turn_number += 1
    engine._take_action(context, actor)
    assert actor.health == 510 and actor.statuses[0].remaining_turns == 1
    assert any(event.kind == "行动跳过后" and event.source_id == actor.id for event in context.events)
    assert all(status.name != "眩晕" for status in actor.statuses)
