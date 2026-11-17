"""判据 战斗-190｜响应预算边界

域：战斗 / 响应与预算
规则来源：链深度到顶只跳过当前效果并留痕，不抛错、不阻止后续合法事件。
判什么：能力与事件深度上限安全跳过并留痕；三类监听自身行动间隔按发动累计与持有者行动刷新；预算耗尽不阻止内部触发；异常退出恢复上下文与触发栈。
不判什么：不以合成监听替代正式构筑的全库验收。
覆盖：见 COVERS。
反例：无事件帧达到能力链上限时抛出当前没有可以修改的战斗事件。
"""
import random

import pytest

from game.core.combat.models import BattleContext, EventFrame, Fighter

COVERS = ("game/core/combat/",)
ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    attrs = {"血气上限": 1000, "神魂上限": 1000, "精神上限": 1000}
    actor = Fighter(id="budget-a", name="budget-a", side=0, attributes=dict(attrs),
        health=500, spirit=500, soul=1000)
    target = Fighter(id="budget-b", name="budget-b", side=1, attributes=dict(attrs),
        health=1000, spirit=1000, soul=1000)
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor], [target]
    context.rebuild_indexes()
    return engine, context, actor, target


@pytest.mark.parametrize("with_frame", [False, True])
def test_ability_cap_skips_without_error_and_next_effect_still_runs(services, with_frame):
    engine, context, actor, target = _scene(services)
    frame = EventFrame("技能施放前", actor, target, {}, set())
    if with_frame:
        context.event_stack.append(frame)
    context.ability_depth = engine._ability_depth_limit
    assert not engine._execute_mechanism(context, actor, target,
        {"能力": "恢复资源", "资源": "血气", "数值": 10, "目标": "自身"}, 1)
    assert actor.health == 500 and context.last_result["能力链跳过"]
    assert context.ability_depth == engine._ability_depth_limit
    if with_frame:
        assert frame.facts["能力链跳过"] and not context.events
        context.event_stack.pop()
    else:
        assert len(context.events) == 1
        assert context.events[0].kind == "响应跳过"
        assert context.events[0].values["原因"] == "能力链达到上限"
    context.ability_depth = 0
    assert engine._execute_mechanism(context, actor, target,
        {"能力": "恢复资源", "资源": "血气", "数值": 10, "目标": "自身"}, 1)
    assert actor.health > 500 and context.ability_depth == 0
    assert not context.trigger_stack


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口", "内部触发"])
def test_own_action_interval_limits_count_at_start_and_reset_only_for_owner(services, mode):
    from game.core.combat.response_chain import ResponseChain
    engine, context, actor, target = _scene(services)
    for owner in (actor, target):
        owner.passives = [{"节点": {"能力": "监听事件", "事件": "技能施放后",
            "响应方式": "结果窗口" if mode == "结果窗口" else "事件窗口",
            "响应ID": 700, "自身行动间隔最多触发": 1,
            "效果": [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}]},
            "监听键": "own-interval", "来源类别": "器律" if mode == "内部触发" else "真意",
            "结算顺序": 1}]
        owner.spirit = 500

    def emit(owner, other):
        if mode != "结果窗口":
            engine._dispatch_event(context, kind="技能施放后", source=owner, target=other)
        else:
            # 每个结果窗口独立收集，排除现有根次数尚待裁定的影响。
            context.response_chain_counts.clear()
            entries = engine.entries_for(context, {"结果": [{"来源": owner.id,
                "目标": other.id, "事件类型": ["技能施放后"], "结果": {}}]})
            chain = ResponseChain(context.rng)
            for entry in entries:
                assert chain.activate(entry)
            chain.resolve()

    emit(actor, target)
    emit(target, actor)
    first = actor.spirit, target.spirit
    assert all(value > 500 for value in first)
    emit(actor, target)
    emit(target, actor)
    assert (actor.spirit, target.spirit) == first
    assert len(context.support_window) == 2
    assert set(context.support_window.values()) == {1}
    context.turn_number += 1
    context.action_number += 1
    engine._take_action(context, target)
    assert {key[0] for key in context.support_window} == {actor.id}
    emit(actor, target)
    emit(target, actor)
    assert actor.spirit == first[0] and target.spirit > first[1]
    assert set(context.support_window.values()) == {1}


def test_interval_is_spent_when_started_even_if_owner_dies_before_resolution(services):
    engine, context, actor, target = _scene(services)
    actor.passives = [{"节点": {"能力": "监听事件", "事件": "技能施放后",
        "响应方式": "事件窗口", "响应ID": 700, "自身行动间隔最多触发": 1,
        "效果": [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}]},
        "监听键": "spent-interval", "来源类别": "真意", "结算顺序": 1}]
    frame = EventFrame("技能施放后", actor, target, {}, set())
    pairs = list(enumerate(engine._compiled_listeners(context)[frame.kind]))
    entries = engine._event_response_entries(context, frame, pairs)
    from game.core.combat.response_chain import ResponseChain
    assert len(entries) == 1 and not context.support_window
    chain = ResponseChain(context.rng)
    assert chain.activate(entries[0])
    assert list(context.support_window.values()) == [1]
    actor.health = 0
    assert not entries[0].available()
    actor.health = 500
    assert not engine._event_response_entries(context, frame, pairs)
    assert actor.spirit == 500 and list(context.support_window.values()) == [1]


def _budget_listener(owner, category, effects):
    owner.passives = [{"节点": {"能力": "监听事件", "事件": "技能施放后",
        "响应方式": "事件窗口", "响应ID": 700,
        "效果": effects}, "监听键": "budget-entry", "来源类别": category,
        "结算顺序": 1}]


def test_event_depth_cap_records_fact_and_keeps_event_without_running_listener(services):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "器律", [{"能力": "恢复资源", "资源": "精神",
        "数值": 10, "目标": "自身"}])
    context.event_depth = engine._event_depth_limit
    frame = engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert frame.facts["链深度跳过"] and actor.spirit == 500
    assert context.event_depth == engine._event_depth_limit and not context.event_stack
    recorded = [e for e in context.events if e.kind == "技能施放后"]
    assert len(recorded) == 1 and recorded[0].values["链深度跳过"]
    context.event_depth = 0
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit > 500 and not context.event_stack and context.event_depth == 0


def test_response_budget_exhaustion_does_not_block_internal_effects_and_resets_next_action(services):
    engine, context, actor, target = _scene(services)
    effects = [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}]
    _budget_listener(actor, "真意", effects)
    context.response_turn = context.turn_number
    context.response_count = context.response_limit
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit == 500 and context.response_count == context.response_limit
    assert not context.trigger_counts and not context.battle_trigger_counts
    assert any(miss["原因"] == "响应预算已满" for miss in context.trigger_misses)
    _budget_listener(actor, "器律", effects)
    context.mark_listener_index_dirty()
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit > 500 and context.response_count == context.response_limit
    before = actor.spirit
    _budget_listener(actor, "真意", effects)
    context.mark_listener_index_dirty()
    context.turn_number += 1
    context.action_number += 1
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit > before and context.response_count == 1


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口", "内部触发"])
def test_listener_exception_restores_execution_context_and_releases_trigger_stack(services, mode):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "器律" if mode == "内部触发" else "真意",
        [{"能力": "不存在的执行器"}])
    if mode == "结果窗口":
        actor.passives[0]["节点"]["响应方式"] = mode
    context.current_ability = "outer"
    context.current_build_instance = "outer-instance"
    context.current_element_composition = {"火": 100}
    context.current_response_id = 55
    context.current_response_entry = "outer-entry"
    if mode == "结果窗口":
        entries = engine.entries_for(context, {"结果": [{"来源": actor.id,
            "目标": target.id, "事件类型": ["技能施放后"], "结果": {}}]})
        assert len(entries) == 1
        with pytest.raises(ValueError, match="未登记原子能力"):
            entries[0].resolve()
    else:
        with pytest.raises(ValueError, match="未登记原子能力"):
            engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert not context.trigger_stack and not context.event_stack
    assert context.event_depth == 0 and context.ability_depth == 0
    assert context.current_ability == "outer" and context.current_build_instance == "outer-instance"
    assert context.current_element_composition == {"火": 100}
    assert context.current_response_id == 55 and context.current_response_entry == "outer-entry"


def test_same_root_counts_across_event_windows_and_next_root_is_fresh(services):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    with engine.root_chain(context):
        parent = context.current_root_chain_id
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        first = actor.spirit
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        assert actor.spirit == first and sum(context.response_chain_counts.values()) == 1
        assert context.current_root_chain_id == parent
    assert context.current_root_chain_id == 0
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit > first


def test_child_root_restores_parent_counts_and_batches_even_after_error(services):
    engine, context, actor, target = _scene(services)
    key = (actor.id, "same")
    with engine.root_chain(context):
        parent = context.current_root_chain_id
        context.response_chain_counts[key] = 1
        context.begin_result_batch("parent-batch")
        context.record_atom_result({"来源": actor.id})
        with pytest.raises(RuntimeError):
            with engine.response_root(context, independent=True):
                assert context.current_root_chain_id != parent
                assert not context.response_chain_counts and context._atom_batch_depth == 0
                context.response_chain_counts[key] = 3
                raise RuntimeError("child-failure")
        assert context.current_root_chain_id == parent
        assert context.response_chain_counts == {key: 1}
        result = context.end_result_batch()
        assert result["链根"] == parent and len(result["结果"]) == 1
    assert context.current_root_chain_id == 0 and not context.chain_active


def test_internal_trigger_ignores_response_root_default_limit(services):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "器律", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    with engine.root_chain(context):
        for _ in range(2):
            engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        assert sum(context.trigger_counts.values()) == 2
        assert not context.response_chain_counts and context.response_count == 0


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口"])
def test_sealed_window_only_charges_admitted_candidate(services, mode):
    from game.core.combat.response_chain import ResponseChain, ResponseWindow
    engine, context, actor, target = _scene(services)
    for owner, rid in ((actor, 1), (target, 2)):
        _budget_listener(owner, "真意", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
        node = owner.passives[0]["节点"]
        node.update({"响应ID": rid, "响应方式": mode, "阵营关系": "任意", "每场战斗最多触发": 1})
        if rid == 1:
            node["封链"] = True
    with engine.root_chain(context):
        frame = EventFrame("技能施放后", actor, target, {}, set())
        if mode == "事件窗口":
            entries = engine._event_response_entries(context, frame,
                list(enumerate(engine._compiled_listeners(context)[frame.kind])))
        else:
            entries = engine.entries_for(context, {"结果": [{"来源": actor.id,
                "目标": target.id, "事件类型": ["技能施放后"], "结果": {}}]})
        assert len(entries) == 2 and not context.battle_trigger_counts
        chain = ResponseChain(context.rng, root_id=context.current_root_chain_id)
        for entry in ResponseWindow(context.rng).order(entries):
            if not chain.activate(entry) and chain.sealed:
                break
        assert len(chain.links) == 1 and context.response_count == 1
        assert {key[0] for key in context.battle_trigger_counts} == {actor.id}
        assert sum(context.response_chain_counts.values()) == 1


def test_reaction_opens_child_root_and_subsequent_parent_event_keeps_parent(services):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "功法", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    actor.passives[0]["功法类型"] = "应对"
    actor.passives[0]["节点"]["每次全场主行动最多触发"] = 1
    with engine.root_chain(context):
        parent = context.current_root_chain_id
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        assert context.current_root_chain_id == parent
        child = next(root for root in context.root_chains.values() if root.root_id != parent)
        assert len(child.windows) == 1 and child.windows[0].window == "应对"
        assert sum(child.trigger_counts.values()) == 1 and not context.response_chain_counts
        frame = engine._dispatch_event(context, kind="普通攻击后", source=actor, target=target)
        assert frame.facts["链根"] == parent


def test_delayed_child_result_reenters_original_root_and_restores_parent(services):
    engine, context, actor, target = _scene(services)
    seen = []
    class Provider:
        def entries_for(self, current, merged):
            from game.core.combat.response_chain import ResponseEntry
            seen.append(current.current_root_chain_id)
            return (ResponseEntry("delayed", actor.id, 1, "delayed", lambda: seen.append(current.current_root_chain_id)),)
    engine_provider = engine._response_provider
    engine._response_provider = Provider()
    try:
        with engine.root_chain(context):
            parent = context.current_root_chain_id
            with engine.response_root(context, independent=True):
                child = context.current_root_chain_id
                context.begin_result_batch("child-result")
                context.record_atom_result({"来源": actor.id, "目标": target.id})
                context.pending_results.append(context.end_result_batch())
            engine._drain_result_windows(context)
            assert seen == [child, child] and context.current_root_chain_id == parent
            assert context.root_chains[child].windows[0].window == "结果"
    finally:
        engine._response_provider = engine_provider
