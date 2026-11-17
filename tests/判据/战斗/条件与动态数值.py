"""判据 战斗-196｜条件与动态数值

域：战斗 / 条件与数值表达式
规则来源：原子能力协议、联锁链条件复核及发动前只读预检。
判什么：事件上下文、判定归属、动态读值与缓存、组合条件、随机预检与响应重判。
不判什么：不重判伤害、控制和响应次数等已验收规则。
覆盖：见 COVERS。
反例：概率表达式把事件金额读成0；指定修士的概率覆盖干扰其他人。
"""
import random
from collections.abc import Mapping

import pytest

from game.core.combat.models import BattleContext, EventFrame, Fighter, Skill, StatusState

COVERS = ("game/core/combat/", "data/战斗/说明.md", "文档/设计/联锁链.md")
ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    attrs = {"血气上限": 1000, "神魂上限": 1000, "精神上限": 1000, "攻击": 100}
    actor = Fighter(id="condition-a", name="甲", side=0, attributes=dict(attrs), health=500, soul=1000, spirit=1000)
    target = Fighter(id="condition-b", name="乙", side=1, attributes=dict(attrs), health=800, soul=1000, spirit=1000)
    ally = Fighter(id="condition-c", name="丙", side=0, attributes=dict(attrs), health=1000, soul=1000, spirit=1000)
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor, ally], [target]
    context.rebuild_indexes()
    return engine, context, actor, target, ally


@pytest.mark.parametrize("origin", ["本次数值", "事件事实"])
def test_probability_expression_receives_current_event_values(services, origin):
    engine, context, actor, target, _ = _scene(services)
    condition = {"能力": "概率条件", "概率": {"能力": "读取数值", "来源": origin, "事实": "概率"}}
    assert engine._conditions_allow(context, actor, target, (condition,), 100, {"概率": 100}, ())
    assert not engine._conditions_allow(context, actor, target, (condition,), 0, {"概率": 0}, ())


def test_probability_override_respects_owner_and_keeps_other_owners_charge(services):
    engine, context, actor, target, _ = _scene(services)
    override = {"方式": "必定失败", "次数": 1, "来源": target.id, "限定": [target.id]}
    context.judgement_overrides["概率"] = [override]
    condition = ({"能力": "概率条件", "概率": 100},)
    assert engine._conditions_allow(context, actor, target, condition, 0, {}, ())
    assert override["次数"] == 1
    assert not engine._conditions_allow(context, target, actor, condition, 0, {}, ())
    assert not context.judgement_overrides["概率"]


def test_random_selector_inside_numeric_condition_is_not_deterministic(services):
    engine, context, actor, target, _ = _scene(services)
    conditions = ({"能力": "数值条件", "比较": "大于", "左值": {
        "能力": "读取数值", "来源": "目标属性", "属性": "攻击",
        "目标": {"能力": "选择目标", "范围": "己方", "排序": "随机"}}, "右值": 0},)
    assert not engine._listener_conditions_deterministic(conditions)


@pytest.mark.parametrize("origin,initial,changed", [
    ("自身当前血气", 500, 400), ("目标当前血气", 800, 600),
    ("本次数值", 42, 43), ("事件事实", 42, 43),
    ("行动条", 20, 80), ("保存结果", 42, 43),
    ("战斗记录", 42, 43), ("构筑计量", 42, 43),
])
def test_cached_condition_reads_current_state(services, origin, initial, changed):
    engine, context, actor, target, _ = _scene(services)
    reader = {"能力": "读取数值", "来源": origin, "名称": "值", "事实": "值", "计量": "值"}
    conditions = ({"能力": "数值条件", "比较": "等于", "左值": reader, "右值": initial},)
    def evaluate(value):
        if origin == "自身当前血气": actor.health = value
        if origin == "目标当前血气": target.health = value
        context.action_progress[target.id] = value / 100
        context.saved_results["值"] = value
        context.records[(target.id, "值")] = [value]
        context.ability_counters[(target.id, "", "值")] = value
        return engine._conditions_allow(context, actor, target, conditions, value, {"值": value}, ())
    assert evaluate(initial)
    assert not evaluate(changed)
    assert evaluate(initial)
    assert len(context.condition_executor_cache) == 1


@pytest.mark.parametrize("mode,expected", [("相加", 9), ("相减", 3), ("相乘", 18), ("相除", 2),
    ("取余", 0), ("乘方", 216), ("取小", 3), ("取大", 6)])
def test_arithmetic_uses_nested_live_event_values(services, mode, expected):
    engine, context, actor, target, _ = _scene(services)
    node = {"能力": "计算数值", "方式": mode,
        "左值": {"能力": "读取数值", "来源": "本次数值"}, "右值": 3}
    assert engine._resolve_value(context, node, actor, target, 6, {}) == expected


@pytest.mark.parametrize("relation,expected", [("全部成立", False), ("任一成立", True), ("全部不成立", False)])
def test_combined_conditions_keep_declared_boolean_relation(services, relation, expected):
    engine, context, actor, target, _ = _scene(services)
    conditions = ({"能力": "组合条件", "关系": relation, "条件": [
        {"能力": "数值条件", "比较": "等于", "左值": 1, "右值": 1},
        {"能力": "数值条件", "比较": "等于", "左值": 1, "右值": 2}]},)
    assert engine._conditions_allow(context, actor, target, conditions, 0, {}, ()) is expected


def test_preflight_restores_random_state_for_random_targets_and_values(services):
    engine, context, actor, target, _ = _scene(services)
    skill = Skill("preflight", "预检", effects=({"能力": "重复执行",
        "次数": {"能力": "随机数值", "最低值": 1, "最高值": 3, "取整": True},
        "效果": [{"能力": "恢复资源", "资源": "血气", "数值": 10,
            "目标": {"能力": "选择目标", "范围": "己方", "排序": "随机"}}]},))
    before = context.rng.getstate()
    assert engine._skill_has_targets(context, actor, target, skill)
    assert context.rng.getstate() == before
    assert actor.health == 500


def _event_entry(engine, context, actor, target, conditions, mode="事件窗口"):
    actor.passives = [{"节点": {"能力": "监听事件", "事件": "技能施放后",
        "响应方式": mode, "响应ID": 700, "条件": conditions,
        "效果": [{"能力": "恢复资源", "资源": "血气", "数值": 10, "目标": "自身"}]},
        "监听键": "condition-entry", "来源类别": "真意", "结算顺序": 1}]
    context.mark_listener_index_dirty()
    if mode == "结果窗口":
        return engine.entries_for(context, {"结果": [{"来源": actor.id, "目标": target.id,
            "事件类型": ["技能施放后"], "结果": {}}]})[0]
    frame = EventFrame("技能施放后", actor, target, {}, set())
    pairs = engine._listeners_for(context, frame.kind, frame)
    return engine._event_response_entries(context, frame, pairs)[0]


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口"])
def test_response_probability_is_not_redrawn_at_resolution(services, mode):
    engine, context, actor, target, _ = _scene(services)
    entry = _event_entry(engine, context, actor, target, [{"能力": "概率条件", "概率": 50}], mode)
    before = context.rng.getstate()
    assert entry.on_activate()
    assert entry.tail_available()
    assert entry.available()
    assert context.rng.getstate() == before


def test_response_numeric_condition_rechecks_current_health(services):
    engine, context, actor, target, _ = _scene(services)
    entry = _event_entry(engine, context, actor, target, [{"能力": "数值条件", "比较": "大于",
        "左值": {"能力": "读取数值", "来源": "自身当前血气"}, "右值": 400}])
    assert entry.available()
    actor.health = 300
    assert not entry.available()
    actor.health = 500
    assert entry.available()


def test_state_condition_and_stack_reader_refresh_after_mutation(services):
    engine, context, actor, target, _ = _scene(services)
    conditions = ({"能力": "状态条件", "状态": "审核标记", "比较": "存在"},
        {"能力": "数值条件", "比较": "等于", "左值": {"能力": "读取数值", "来源": "状态层数", "状态": "审核标记"}, "右值": 2})
    assert not engine._conditions_allow(context, actor, target, conditions, 0, {}, ())
    status = StatusState("审核标记", stacks=2, max_stacks=3)
    target.statuses.append(status)
    assert engine._conditions_allow(context, actor, target, conditions, 0, {}, ())
    status.stacks = 1
    assert not engine._conditions_allow(context, actor, target, conditions, 0, {}, ())
    target.statuses.remove(status)
    assert not engine._conditions_allow(context, actor, target, conditions, 0, {}, ())


def test_formal_numeric_conditions_match_uncached_interpreter(services):
    engine, context, actor, target, _ = _scene(services)
    def walk(value):
        if isinstance(value, Mapping):
            if value.get("能力") == "数值条件":
                yield value
            for child in value.values():
                yield from walk(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                yield from walk(child)
    tested = 0
    for entity in services.core.data.numbered_entities():
        for condition in walk(entity.value):
            for health in (100, 900):
                actor.health = health
                before = context.rng.getstate()
                expected = engine._condition_numeric(context, actor, target, condition, health, {"实际伤害": health}, ())
                context.rng.setstate(before)
                actual = engine._conditions_allow(context, actor, target, (condition,), health, {"实际伤害": health}, ())
                assert actual == expected, (entity.entity_id, condition, health)
            tested += 1
    assert tested > 0


def test_compiled_conditional_executes_current_branch_each_time(services):
    engine, context, actor, target, _ = _scene(services)
    node = {"能力": "条件执行", "条件": [{"能力": "数值条件", "比较": "大于",
        "左值": {"能力": "读取数值", "来源": "自身当前血气"}, "右值": 400}],
        "成立效果": [{"能力": "修改构筑计量", "计量": "审核", "方式": "设置", "数值": 1, "目标": "自身"}],
        "不成立效果": [{"能力": "修改构筑计量", "计量": "审核", "方式": "设置", "数值": 2, "目标": "自身"}]}
    assert engine._execute_mechanism(context, actor, target, node, 1)
    assert context.ability_counters[(actor.id, "", "审核")] == 1
    actor.health = 300
    assert engine._execute_mechanism(context, actor, target, node, 1)
    assert context.ability_counters[(actor.id, "", "审核")] == 2


@pytest.mark.parametrize("mode", ["相除", "取余"])
def test_zero_divisor_returns_zero_and_then_applies_bounds(services, mode):
    engine, context, actor, target, _ = _scene(services)
    node = {"能力": "计算数值", "方式": mode, "左值": 7, "右值": 0}
    assert engine._resolve_value(context, node, actor, target) == 0
    bounded = dict(node, 最低值=2, 最高值=3)
    assert engine._resolve_value(context, bounded, actor, target) == 2


def test_random_skill_selector_is_not_deterministic(services):
    engine, _, _, _, _ = _scene(services)
    conditions = ({"能力": "数值条件", "比较": "大于", "左值": {
        "能力": "读取数值", "来源": "技能冷却",
        "技能": {"能力": "选择技能", "范围": "全部技能", "排序": "随机"}}, "右值": 0},)
    assert not engine._listener_conditions_deterministic(conditions)


@pytest.mark.parametrize("mode", ["事件窗口", "结果窗口"])
@pytest.mark.parametrize("relation,probability,comparison", [
    ("全部成立", 50, "大于"), ("任一成立", 0, "大于"), ("全部不成立", 0, "小于")])
def test_mixed_combination_freezes_random_leaf_and_rechecks_health(services, mode, relation, probability, comparison):
    engine, context, actor, target, _ = _scene(services)
    conditions = [{"能力": "组合条件", "关系": relation, "条件": [
        {"能力": "概率条件", "概率": probability},
        {"能力": "数值条件", "比较": comparison, "左值": {
            "能力": "读取数值", "来源": "自身当前血气"}, "右值": 400}]}]
    entry = _event_entry(engine, context, actor, target, conditions, mode)
    before = context.rng.getstate()
    assert entry.tail_available() and entry.available()
    actor.health = 300
    assert not entry.on_activate()
    assert not entry.tail_available() and not entry.available()
    assert context.rng.getstate() == before
    actor.health = 500
    assert entry.available()
    assert conditions[0]["条件"][0]["能力"] == "概率条件"


def test_sampling_is_local_to_one_candidate_and_keeps_top_level_short_circuit(services):
    engine, context, actor, target, _ = _scene(services)
    condition = {"能力": "概率条件", "概率": 50}
    first, frozen = engine._sample_response_conditions(context, actor, target, [condition], 0, {}, ())
    assert first
    before = context.rng.getstate()
    assert engine._conditions_allow(context, actor, target, frozen, 0, {}, ())
    assert context.rng.getstate() == before
    second, _ = engine._sample_response_conditions(context, actor, target, [condition], 0, {}, ())
    assert not second and context.rng.getstate() != before
    before = context.rng.getstate()
    impossible = {"能力": "数值条件", "比较": "等于", "左值": 1, "右值": 0}
    allowed, _ = engine._sample_response_conditions(context, actor, target, [impossible, condition], 0, {}, ())
    assert not allowed and context.rng.getstate() == before


def test_sampled_random_selector_does_not_advance_rng_during_recheck(services):
    engine, context, actor, target, _ = _scene(services)
    conditions = [{"能力": "数值条件", "比较": "大于", "左值": {
        "能力": "读取数值", "来源": "目标属性", "属性": "攻击",
        "目标": {"能力": "选择目标", "范围": "己方", "排序": ["随机"]}}, "右值": 0}]
    allowed, frozen = engine._sample_response_conditions(context, actor, target, conditions, 0, {}, ())
    assert allowed
    before = context.rng.getstate()
    assert engine._conditions_allow(context, actor, target, frozen, 0, {}, ())
    assert context.rng.getstate() == before
