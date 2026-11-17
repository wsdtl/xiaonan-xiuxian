"""判据 战斗-190｜响应预算边界

域：战斗 / 响应与预算
规则来源：联锁链及本批用户裁定；主行动共享根，应对独立根并恢复父根；按合法发动累计，内部触发与服丹本身不占响应预算。
判什么：各入口与根归属；合法准入、各层次数及回滚；形态/复活/嵌套重入；深度、队列和预算耗尽留痕；服丹及派生响应；异常退出恢复上下文。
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


@pytest.mark.parametrize("restore_action", [False, True])
def test_rollback_restores_response_accounting_roots_and_pending_results(services, restore_action):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    with engine.root_chain(context):
        parent = context.current_root_chain_id
        context.begin_result_batch("outer")
        snapshot = engine._transaction_snapshot(context)
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        assert actor.spirit > 500 and context.response_count == 1
        assert context.response_chain_counts
        with engine.response_root(context, independent=True):
            child = context.current_root_chain_id
            context.begin_result_batch("rolled-back-child")
            context.record_atom_result({"来源": actor.id, "目标": target.id})
            context.pending_results.append(context.end_result_batch())
        restore = engine._restore_action_checkpoint if restore_action else engine._restore_transaction
        restore(context, snapshot)
        assert actor.spirit == 500 and not context.trigger_counts
        assert not context.response_chain_counts and not context.response_chain_source_counts
        assert context.response_count == 0 and context.response_turn == -1
        assert context.current_root_chain_id == parent and child not in context.root_chains
        assert not context.pending_results and not context.root_chains[parent].windows
        assert context.end_result_batch() is None
        # 回滚后相同声明应可发动，候选缓存不能保留耗尽结果。
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        assert actor.spirit > 500 and context.response_count == 1


def test_same_source_limit_is_independent_from_total_root_and_action_limits(services):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    actor.passives[0]["节点"].update({"每条根链最多触发": 0,
        "同一事件来源每条根链最多触发": 1, "阵营关系": "任意"})
    with engine.root_chain(context):
        for source in (actor, target, actor, target):
            engine._dispatch_event(context, kind="技能施放后", source=source, target=actor)
        assert sum(context.response_chain_counts.values()) == 2
        assert sum(context.response_chain_source_counts.values()) == 2
        assert {key[1] for key in context.response_chain_source_counts} == {actor.id, target.id}
        assert context.response_count == 2


@pytest.mark.parametrize("change", ["form", "revive"])
def test_form_change_or_actual_revive_does_not_refresh_same_root_quota(services, change):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    with engine.root_chain(context):
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        if change == "form":
            assert engine._execute_mechanism(context, actor, actor,
                {"能力": "切换形态", "形态": "测试形态", "目标": "自身"})
        else:
            actor.health = 0
            assert engine._execute_mechanism(context, target, actor,
                {"能力": "复活", "精神百分比": 10,
                 "目标": {"能力": "选择目标", "范围": "当前目标", "生存状态": "死亡"}})
        before = actor.spirit
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        assert actor.spirit == before and sum(context.response_chain_counts.values()) == 1
        assert not context.trigger_stack
    engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    assert actor.spirit > before


def test_nested_triggered_skill_reenters_event_without_bypassing_root_quota(services):
    from game.core.combat.models import Skill
    engine, context, actor, target = _scene(services)
    skill = Skill("nested-budget", "嵌套", effects=({"能力": "恢复资源",
        "资源": "精神", "数值": 1, "目标": "自身"},))
    actor.skills = [skill]
    _budget_listener(actor, "真意", [{"能力": "触发技能", "技能": {
        "能力": "选择技能", "范围": "指定技能", "名称": skill.key}, "目标": "自身"}])
    with engine.root_chain(context):
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
        assert skill.uses == 1 and sum(context.response_chain_counts.values()) == 1
        assert not context.trigger_stack and context.triggered_skill_depth == 0
    assert not context.event_stack and context.event_depth == 0


def test_triggered_skill_depth_cap_reports_skip_and_recovers_next_attempt(services):
    from game.core.combat.models import Skill
    engine, context, actor, target = _scene(services)
    skill = Skill("depth-child", "深度", effects=({"能力": "恢复资源",
        "资源": "精神", "数值": 1, "目标": "自身"},))
    actor.skills = [skill]
    effect = {"能力": "触发技能", "技能": {"能力": "选择技能", "范围": "指定技能", "名称": skill.key}, "目标": "自身"}
    limit = int(engine.catalog.action_rules.get("触发技能嵌套上限", engine.MAX_TRIGGERED_SKILLS))
    context.triggered_skill_depth = limit
    assert not engine._execute_mechanism(context, actor, target, effect)
    assert skill.uses == 0 and context.triggered_skill_depth == limit
    assert any(e.values.get("原因") == "触发技能嵌套达到上限" for e in context.events)
    context.triggered_skill_depth = 0
    assert engine._execute_mechanism(context, actor, target, effect)
    assert skill.uses == 1 and context.triggered_skill_depth == 0


def test_result_queue_cap_reports_dropped_windows_and_releases_drain_guard(services):
    from game.core.combat.response_chain import ResponseEntry, MAX_CHAIN_LINKS
    engine, context, actor, target = _scene(services)
    seen = []
    looping = [True]
    class Provider:
        def entries_for(self, current, merged):
            def resolve():
                seen.append(1)
                if looping[0]:
                    current.pending_results.append({"事件": "next", "结果": ()})
            return (ResponseEntry(str(len(seen)), actor.id, 1, "循环结果", resolve),)
    previous = engine._response_provider
    engine._response_provider = Provider()
    try:
        with engine.root_chain(context):
            context.pending_results.append({"事件": "first", "结果": ()})
            engine._drain_result_windows(context)
            assert len(seen) == MAX_CHAIN_LINKS and not context.pending_results
            assert context.result_drain_depth == 0
            assert any(e.values.get("原因") == "结果窗口达到上限" and e.amount == 1 for e in context.events)
            looping[0] = False
            context.pending_results.append({"事件": "later", "结果": ()})
            engine._drain_result_windows(context)
            assert len(seen) == MAX_CHAIN_LINKS + 1
    finally:
        engine._response_provider = previous


def test_extreme_queue_cap_reports_dropped_callbacks_and_restores_suppression(services):
    from game.core.combat.response_chain import MAX_CHAIN_LINKS
    engine, context, actor, target = _scene(services)
    seen = []
    context.pending_extreme_responses = [(actor.id, lambda: seen.append(1)) for _ in range(MAX_CHAIN_LINKS + 1)]
    engine._resolve_extreme_responses(context)
    assert len(seen) == MAX_CHAIN_LINKS and not context.pending_extreme_responses
    assert not context.suppress_result_windows
    assert any(e.values.get("原因") == "极应对队列达到上限" and e.amount == 1 for e in context.events)


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口"])
@pytest.mark.parametrize("exhausted", [False, True])
def test_medicine_does_not_spend_response_budget_but_derived_responses_do(services, mode, exhausted):
    from game.core.combat.contracts import CombatMedicineSpec
    engine, context, actor, target = _scene(services)
    actor.auto_medicine = True
    actor.health = 100
    actor.medicine_threshold = .3
    actor.inventory = {"medicine": 1}
    context.medicine_definitions = {"medicine": CombatMedicineSpec("medicine", "120001", "01", "血气", 50)}
    _budget_listener(actor, "真意", [{"能力": "添加状态", "状态": {"名称": "药后响应"}, "目标": "自身"}])
    actor.passives[0]["节点"].update({"事件": "恢复后", "响应方式": mode})
    context.response_turn = context.turn_number
    context.response_limit = 1
    context.response_count = 1 if exhausted else 0
    engine._use_medicine(context, actor)
    assert actor.health == pytest.approx(600) and actor.inventory["medicine"] == 0
    assert actor.consumed_items["medicine"] == 1 and context.response_count == 1
    assert any(status.name == "药后响应" for status in actor.statuses) is (not exhausted)
    assert not context.pending_results and context.current_root_chain_id == 0


def test_action_and_battle_quotas_remain_independent_across_roots(services):
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    actor.passives[0]["节点"].update({"每次全场主行动最多触发": 1, "每场战斗最多触发": 2})
    def emit():
        engine._dispatch_event(context, kind="技能施放后", source=actor, target=target)
    emit()
    first = actor.spirit
    emit()
    assert actor.spirit == first
    context.turn_number += 1
    context.action_number += 1
    context.trigger_counts.clear()
    emit()
    second = actor.spirit
    assert second > first and sum(context.battle_trigger_counts.values()) == 2
    context.turn_number += 1
    context.action_number += 1
    context.trigger_counts.clear()
    emit()
    assert actor.spirit == second and not context.trigger_counts


def test_cancelled_admitted_response_keeps_budget_and_quota(services):
    from game.core.combat.response_chain import ResponseChain
    engine, context, actor, target = _scene(services)
    _budget_listener(actor, "真意", [{"能力": "恢复资源", "资源": "精神", "数值": 10, "目标": "自身"}])
    with engine.root_chain(context):
        frame = EventFrame("技能施放后", actor, target, {}, set())
        pairs = list(enumerate(engine._compiled_listeners(context)[frame.kind]))
        entries = engine._event_response_entries(context, frame, pairs)
        chain = ResponseChain(context.rng, root_id=context.current_root_chain_id)
        assert chain.activate(entries[0])
        chain.tail.cancelled = True
        chain.resolve()
        assert actor.spirit == 500 and context.response_count == 1
        assert sum(context.response_chain_counts.values()) == 1
        assert sum(context.battle_trigger_counts.values()) == 1
        assert not engine._event_response_entries(context, frame, pairs)


def test_child_events_use_same_root_identity_in_both_report_fields(services):
    engine, context, actor, target = _scene(services)
    with engine.root_chain(context):
        parent = context.current_root_chain_id
        with engine.response_root(context, independent=True):
            child = context.current_root_chain_id
            frame = engine._dispatch_event(context, kind="普通攻击后", source=actor, target=target)
            assert frame.facts["根链"] == frame.facts["链根"] == child != parent
            context.event("响应跳过", actor, target, "diagnostic", dispatch=False)
            assert context.events[-1].values["根链"] == context.events[-1].values["链根"] == child
