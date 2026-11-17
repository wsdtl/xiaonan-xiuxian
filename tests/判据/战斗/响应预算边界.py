"""判据 战斗-190｜响应预算边界

域：战斗 / 响应与预算
规则来源：链深度到顶只跳过当前效果并留痕，不抛错、不阻止后续合法事件。
判什么：能力深度上限有无事件帧均可跳过；恢复深度后正常执行，计数和资源不被上限路径污染。
不判什么：根链归属与跨窗口次数范围等待用户裁定，不在本阶段擅自确定。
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
