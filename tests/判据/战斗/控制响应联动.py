"""判据 战斗-186｜控制响应联动

域：战斗 / 响应
规则来源：联锁链逐节重判，控制不取消整链；技能限制覆盖主动与触发施放。
判什么：十一种控制在后发先至链中落地；后续链节继续；触发技能与普攻按限制重判。
不判什么：不重测各控制独立行为与完整内容平衡；触发预算由既有链判据覆盖。
覆盖：见 COVERS。
反例：链内施加控制后技能照放，或控制使无关后续链节一起消失。
"""
import random

import pytest

from game.core.combat.models import ActionIntent, BattleContext, Fighter, Skill
from game.core.combat.response_chain import ResponseChain, ResponseEntry

COVERS = ("game/core/combat/", "data/战斗/规则/行动.json")
ALWAYS = False
KINDS = ("沉默", "缴械", "眩晕", "睡眠", "魅惑", "混乱", "减速", "减疗", "禁疗", "推条", "打断")


def _scene(services):
    engine = services.core.combat._require_engine()
    def unit(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "血气上限": 1000, "气血上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "力量": 20, "攻击": 20, "普通攻击威力": 100,
            "命中率": 10000, "闪避率": 0, "速度": 100,
        }, health=1000, spirit=1000, soul=1000)
    actor, enemy = unit("chain-actor", 0), unit("chain-enemy", 1)
    context = BattleContext(random.Random(12), actor, enemy, {}, engine=engine)
    context.left_team, context.right_team = [actor], [enemy]
    context.rebuild_indexes()
    return engine, context, actor, enemy


@pytest.mark.parametrize("kind", KINDS)
def test_control_effect_resolves_in_chain_without_cancelling_other_links(services, kind):
    engine, context, actor, enemy = _scene(services)
    context.action_intent = ActionIntent(actor.id, "普通攻击", enemy.id)
    if kind == "推条":
        effect = {"能力": "修改行动条", "控制类型": kind, "方式": "增加", "数值": 20}
    elif kind == "打断":
        effect = {"能力": "修改行动意图", "控制类型": kind, "字段": "取消"}
    else:
        state = {"名称": kind, "控制类型": kind, "剩余行动": 2}
        if kind == "减速":
            state["属性"] = {"速度": -10}
        if kind == "减疗":
            state["百分比属性"] = {"受疗加成": -30}
        effect = {"能力": "添加状态", "状态": state}
    order = []
    def control():
        assert engine._execute_mechanism(context, enemy, actor, effect, 1)
        order.append("control")
    def remaining():
        order.append("remaining")
        if kind == "推条":
            assert context.action_delay[actor.id] > 0
        elif kind == "打断":
            assert context.action_intent.cancelled
        else:
            assert any(s.control_type == kind for s in actor.statuses)
    chain = ResponseChain(context.rng, root_id=1, window="事件")
    assert chain.activate(ResponseEntry("remaining", actor.id, 1, "remaining", resolve=remaining))
    assert chain.activate(ResponseEntry("control", enemy.id, 2, "control", resolve=control))
    chain.resolve()
    assert order == ["control", "remaining"]


@pytest.mark.parametrize("kind", ("沉默", "缴械", "眩晕", "睡眠"))
@pytest.mark.parametrize("triggered", (False, True))
def test_control_rechecks_skill_and_basic_attack_when_link_resolves(services, kind, triggered):
    engine, context, actor, enemy = _scene(services)
    skill = Skill(key="chain-skill", name="链中技能", spirit_cost=10,
                  cooldown_actions=3, effects=({"能力": "添加状态", "状态": {"名称": "技能确已执行"}},))
    actor.skills.append(skill)
    results = []
    chain = ResponseChain(context.rng)
    def cast():
        results.append(engine._cast_skill(context, actor, enemy, skill, triggered=triggered))
        results.append(engine._basic_attack(context, actor, enemy))
    def control():
        assert engine._ability_add_status(context, enemy, actor, {"状态": {
            "名称": kind, "控制类型": kind, "剩余行动": 2,
        }}, 1)
    assert chain.activate(ResponseEntry("cast", actor.id, 1, "cast", resolve=cast))
    assert chain.activate(ResponseEntry("control", enemy.id, 2, "control", resolve=control))
    chain.resolve()
    assert results == ([True, False] if kind == "缴械" else [False, kind == "沉默"])
    if kind != "缴械":
        assert actor.spirit == 1000 and not actor.cooldowns and skill.uses == 0


@pytest.mark.parametrize("mode", ("事件窗口", "结果窗口"))
def test_control_response_respects_battle_trigger_lock(services, mode):
    from game.core.combat import CombatFormationSpec
    engine, context, actor, enemy = _scene(services)
    actor.passives = [{
        "节点": {
            "能力": "监听事件", "事件": "阵法冲击后", "观察角色": "来源",
            "阵营关系": "自身", "响应ID": 7001, "响应方式": mode,
            "每场战斗最多触发": 1,
            "效果": [{"能力": "添加状态", "状态": {
                "名称": "沉默", "控制类型": "沉默", "剩余行动": 2,
            }, "目标": {"能力": "选择目标", "范围": "敌方"}}],
        },
        "监听键": "控制触发锁核对", "来源类别": "真意",
        "结算顺序": 1, "属性构成": {"无相": 100},
    }]
    # Use a real formation result producer, covering event dispatch and merged result routing.
    prepared = services.core.combat._prepared_formation(
        CombatFormationSpec("530010", "黄品", position=0, target_policy="前排"),
        side=0, ordinal=0,
    )
    formation = engine.build(prepared)
    context.formations = [formation]
    for action in (1, 100):
        context.action_number = action
        formation.next_rotation = 0
        engine._rotate_formations(context)
        engine._drain_result_windows(context)
    added = [e for e in context.events
             if e.kind == "添加状态后" and e.values.get("状态") == "沉默"]
    assert len(added) == 1
    assert any(s.control_type == "沉默" for s in enemy.statuses)
    assert not context.trigger_stack
