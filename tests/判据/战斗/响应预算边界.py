"""判据 战斗-190｜响应预算边界

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import random


import pytest


from plugins.xiuxian.game.core.combat.models import BattleContext, Fighter


COVERS = ('plugins/xiuxian/game/core/combat/',)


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


def _budget_listener(owner, category, effects):
    owner.passives = [{"节点": {"能力": "监听事件", "事件": "技能施放后",
        "响应方式": "事件窗口", "响应ID": 700,
        "效果": effects}, "监听键": "budget-entry", "来源类别": category,
        "结算顺序": 1}]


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
