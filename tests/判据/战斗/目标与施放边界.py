"""判据 战斗-189｜目标与施放边界

域：战斗 / 目标与施放
规则来源：战斗核心目标边界要求效果无目标跳过、不隐式回退；其他己方排除本编组。
判什么：目标身份、生存、阵营、排序与分支；其他己方排除自身；空目标触发不回退；链式简写一致；嵌套施放恢复外层技能上下文。
不判什么：发动计费、目标锁定与无目标轮询的新边界待裁定。
覆盖：见 COVERS。
反例：空目标触发技能打向传入对象，或其他己方指向自己。
"""
import random

import pytest

from game.core.combat.models import BattleContext, Fighter, Skill

COVERS = ("game/core/combat/",)
ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    attrs = {"攻击": 100, "力量": 100, "血气上限": 1000, "气血上限": 1000,
             "神魂上限": 1000, "精神上限": 1000, "伤害加成": 100, "速度": 100}
    def unit(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes=dict(attrs),
                       health=1000, spirit=1000, soul=1000)
    actor, target, ally = unit("actor", 0), unit("enemy", 1), unit("ally", 0)
    context = BattleContext(random.Random(9), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor, ally], [target]
    context.rebuild_indexes()
    return engine, context, actor, target, ally


@pytest.mark.parametrize("scope", ["其他己方", "友方单位"])
@pytest.mark.parametrize("grouped", [False, True])
def test_other_allies_exclude_self_and_same_group(services, scope, grouped):
    engine, context, actor, target, ally = _scene(services)
    if grouped:
        actor.combat_group_id = "own"
        ally.combat_group_id = "other"
    selector = {"能力": "选择目标", "范围": scope, "选择全部": True}
    assert engine._select_targets(context, actor, target, selector) == [ally]
    if grouped:
        ally.combat_group_id = actor.combat_group_id
        assert engine._select_targets(context, actor, target, selector) == []


def test_trigger_skill_does_not_fallback_from_empty_selector(services):
    engine, context, actor, target, ally = _scene(services)
    skill = Skill("test-skill", "目标实验", spirit_cost=10, cooldown_actions=3,
        effects=({"能力": "造成伤害", "数值": 100, "能否暴击": False, "能否格挡": False},))
    actor.skills = [skill]
    effect = {"技能": {"能力": "选择技能", "范围": "指定技能", "名称": skill.key},
        "目标": {"能力": "选择目标", "范围": "己方", "生存状态": "死亡"}}
    assert not engine._ability_trigger_skill(context, actor, target, effect, 1)
    assert actor.spirit == 1000 and target.health == 1000
    assert skill.uses == 0 and not actor.cooldowns
    ally.health = 0
    effect["目标"]["生存状态"] = "存活"
    assert engine._ability_trigger_skill(context, actor, target, effect, 1)
    assert actor.spirit == 990 and actor.health < 1000


@pytest.mark.parametrize("scope,expected", [("自身", "actor"), ("当前目标", "enemy"),
    ("己方", "actor"), ("敌方", "enemy"), ("链式", "enemy")])
def test_target_scope_identity_and_life_are_rechecked(services, scope, expected):
    engine, context, actor, target, ally = _scene(services)
    selector = {"能力": "选择目标", "范围": scope}
    assert engine._select_targets(context, actor, target, selector)[0].id == expected
    chosen = actor if expected == "actor" else target
    chosen.health = 0
    assert chosen not in engine._select_targets(context, actor, target, selector)
    selector = {**selector, "生存状态": "死亡"}
    assert chosen in engine._select_targets(context, actor, target, selector)
    chosen.health = 1000
    assert engine._ability_modify_ownership(context, actor, target,
        {"字段": "阵营", "阵营": "己方", "目标": "当前目标"}, 1)
    assert target not in engine._select_targets(context, actor, target,
        {"能力": "选择目标", "范围": "敌方", "选择全部": True})


def test_random_selection_is_seeded_without_repeated_targets(services):
    engine, context, actor, target, ally = _scene(services)
    selector = {"能力": "选择目标", "范围": "全体", "排序": "随机", "数量": 3}
    context.rng.seed(34)
    first = engine._select_targets(context, actor, target, selector)
    context.rng.seed(34)
    assert engine._select_targets(context, actor, target, selector) == first
    assert len({f.id for f in first}) == 3
    assert {f.id for f in first} == {actor.id, target.id, ally.id}


def test_group_filters_sorting_and_count_use_current_resources(services):
    engine, context, actor, target, ally = _scene(services)
    actor.health, ally.health = 800, 200
    selector = {"能力": "选择目标", "范围": "己方", "排序": ["血气比例从低到高"],
                "排除满值": ["血气"], "数量": 1}
    assert engine._select_targets(context, actor, target, selector) == [ally]
    ally.health = 1000
    assert engine._select_targets(context, actor, target, selector) == [actor]
    actor.health = 1000
    assert engine._select_targets(context, actor, target, selector) == []


def test_target_branch_skips_empty_first_branch(services):
    engine, context, actor, target, ally = _scene(services)
    effect = {"能力": "恢复资源", "资源": "血气", "数值": 10, "目标分支": {
        "方式": "顺序", "分支": [
            {"目标": {"能力": "选择目标", "范围": "己方", "生存状态": "死亡"}},
            {"目标": {"能力": "选择目标", "范围": "自身"}}]}}
    actor.health = 500
    assert engine._execute_mechanism(context, actor, target, effect, 1)
    assert actor.health > 500 and ally.health == 1000


def test_chain_scope_shorthand_matches_full_selector(services):
    engine, context, actor, target, ally = _scene(services)
    assert engine._select_targets(context, actor, target, "链式") == [target]
    assert engine._select_targets(context, actor, target,
        {"能力": "选择目标", "范围": "链式"}) == [target]


def test_nested_cast_restores_outer_skill_and_damage_power(services):
    losses = []
    for nested in (False, True):
        engine, context, actor, target, ally = _scene(services)
        actor.attributes["技能威力"] = 200
        actor.health = 500
        child = Skill("child", "内层", effects=({"能力": "恢复资源",
            "资源": "血气", "数值": 1, "目标": "自身"},))
        damage = {"能力": "造成伤害", "数值": 100,
            "能否暴击": False, "能否格挡": False}
        trigger = {"能力": "触发技能", "技能": {"能力": "选择技能",
            "范围": "指定技能", "名称": "child"}, "目标": "自身"}
        outer = Skill("outer", "外层", effects=((trigger, damage) if nested else (damage,)))
        actor.skills = [outer, child]
        actor.current_skill = "previous"
        assert engine._run_skill_effects(context, actor, target, outer, 1)
        losses.append(1000 - target.health)
        assert actor.current_skill == "previous"
    assert losses[0] > 0 and losses[0] == losses[1]


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口"])
@pytest.mark.parametrize("last_owner_dead", [False, True])
def test_response_entries_keep_their_own_owner_and_response_id(services, mode, last_owner_dead):
    from game.core.combat.models import EventFrame
    from game.core.combat.response_chain import ResponseChain
    engine, context, actor, target, ally = _scene(services)
    for owner, rid in ((actor, 701), (ally, 702)):
        owner.passives = [{"节点": {
            "能力": "监听事件", "事件": "技能施放前", "观察角色": "来源",
            "阵营关系": "任意己方", "响应ID": rid, "响应方式": mode,
            "效果": [{"能力": "添加状态", "状态": {"名称": "独立响应"},
                "目标": "自身"}],
        }, "监听键": owner.id, "来源类别": "真意", "结算顺序": 1}]
    facts = {"来源": actor.id, "目标": target.id}
    if mode == "事件窗口":
        frame = EventFrame("技能施放前", actor, target, facts, set())
        pairs = list(enumerate(engine._compiled_listeners(context)[frame.kind]))
        entries = engine._event_response_entries(context, frame, pairs)
    else:
        entries = engine.entries_for(context, {"结果": [{"来源": actor.id,
            "目标": target.id, "事件类型": ["技能施放前"], "结果": facts}]})
    assert len(entries) == 2
    if last_owner_dead:
        ally.health = 0
    chain = ResponseChain(context.rng)
    for entry in entries:
        assert chain.activate(entry, state=facts)
    chain.resolve(before_link=lambda link: engine._bind_chain_state(context, link))
    assert any(status.name == "独立响应" for status in actor.statuses)
    assert any(status.name == "独立响应" for status in ally.statuses) is (not last_owner_dead)
    emitted = [event for event in context.events if event.kind == "添加状态后"
        and event.values.get("状态") == "独立响应"]
    assert {event.source_id: event.values["响应ID"] for event in emitted} == (
        {actor.id: 701} if last_owner_dead else {actor.id: 701, ally.id: 702})


def test_result_responses_recheck_each_result_target(services):
    from game.core.combat.response_chain import ResponseChain
    engine, context, actor, target, ally = _scene(services)
    for owner, rid in ((actor, 711), (ally, 712)):
        owner.passives = [{"节点": {
            "能力": "监听事件", "事件": "造成伤害后", "观察角色": "来源",
            "响应ID": rid, "响应方式": "结果窗口",
            "效果": [{"能力": "添加状态", "状态": {"名称": "各自目标"},
                "目标": "自身"}],
        }, "监听键": owner.id, "来源类别": "真意", "结算顺序": 1}]
    results = [{"来源": source.id, "目标": dest.id, "事件类型": ["造成伤害后"],
        "结果": {"实际伤害": 10}} for source, dest in ((actor, target), (ally, actor))]
    entries = engine.entries_for(context, {"结果": results})
    assert len(entries) == 2
    target.health = 0
    chain = ResponseChain(context.rng)
    for entry in entries:
        assert chain.activate(entry)
    chain.resolve(before_link=lambda link: engine._bind_chain_state(context, link))
    assert not actor.statuses
    assert [status.name for status in ally.statuses] == ["各自目标"]


@pytest.mark.parametrize("triggered", [False, True])
@pytest.mark.parametrize("dead", [False, True])
def test_refused_cast_has_no_cost_cooldown_cursor_or_damage(services, triggered, dead):
    engine, context, actor, target, ally = _scene(services)
    skill = Skill("refused", "不合法施放", spirit_cost=10, cooldown_actions=3,
        effects=({"能力": "造成伤害", "数值": 100},))
    actor.skills = [skill]
    actor.skill_cursor = 3
    actor.spirit = 9
    if dead:
        actor.health = 0
        actor.spirit = 1000
    before = actor.spirit
    assert not engine._cast_skill(context, actor, target, skill, triggered=triggered)
    assert actor.spirit == before and actor.skill_cursor == 3
    assert not actor.cooldowns and skill.uses == 0 and target.health == 1000
    failed = [e for e in context.events if e.kind == "技能施放失败后"]
    if not dead:
        assert len(failed) == 1 and failed[0].values["原因"] == "精神不足"
    assert not any(e.kind == "技能施放后" for e in context.events)


def test_priority_changes_real_action_target_and_excludes_allies_and_dead(services):
    from dataclasses import replace
    from game.core.combat.fixed_rules import TargetPriority
    engine, context, actor, target, ally = _scene(services)
    weak = replace(target, id="weak", name="weak", health=500)
    dead = replace(target, id="dead", name="dead", health=0)
    context.right_team.extend([weak, dead])
    context.rebuild_indexes()
    ally.health = 1
    actor.target_priority = TargetPriority("血气比例")
    actor.attributes.update({"命中率": 10000, "普通攻击威力": 100})
    engine._take_action(context, actor)
    assert weak.health < 500 and target.health == 1000
    assert ally.health == 1 and dead.health == 0


@pytest.mark.parametrize("ability", ["造成伤害", "双资源伤害"])
def test_group_cap_and_decay_reach_real_damage_results(services, ability):
    from dataclasses import replace
    engine, context, actor, target, ally = _scene(services)
    second = replace(target, id="second", name="second")
    third = replace(target, id="third", name="third")
    context.right_team.extend([second, third])
    context.rebuild_indexes()
    assert engine._execute_mechanism(context, actor, target, {
        "能力": ability, "数值": 100, "最多目标": 2, "群体衰减": .5,
        "能否暴击": False, "能否格挡": False,
        "目标": {"能力": "选择目标", "范围": "敌方", "选择全部": True},
    }, 1)
    first = 100 if ability == "双资源伤害" else 92
    assert [f.health for f in (target, second, third)] == [1000 - first, 1000 - first / 2, 1000]
    if ability == "双资源伤害":
        assert [f.soul for f in (target, second, third)] == [900, 950, 1000]


@pytest.mark.parametrize("retirement", ["血气归零", "神魂归零", "退场"])
def test_retired_actor_cannot_start_free_triggered_skill(services, retirement):
    engine, context, actor, target, ally = _scene(services)
    if retirement == "血气归零":
        actor.health = 0
    elif retirement == "神魂归零":
        actor.soul = 0
    else:
        actor.active = False
    skill = Skill("free-trigger", "免费触发", effects=({
        "能力": "造成伤害", "数值": 100, "能否暴击": False, "能否格挡": False},))
    actor.skills = [skill]
    allowed = engine._skill_cast_allowed(context, actor, skill, ignore_cost=True)
    cast = engine._cast_skill(context, actor, target, skill, triggered=True, ignore_cost=True)
    assert (allowed, cast, target.health) == (False, False, 1000)
    assert target.health == 1000 and skill.uses == 0 and not actor.cooldowns
