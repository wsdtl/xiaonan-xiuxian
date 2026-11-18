"""判据 战斗-192｜终局收尾边界

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import asyncio


from dataclasses import replace


import pytest


from game.core.combat import CombatantSpec, CombatRequest, CombatReportSpec


COVERS = ('game/core/combat/',)


ALWAYS = False


def _unit(uid, **kwargs):
    values = dict(id=uid, name=uid, attributes={
        "力量": 0, "血气上限": 1000, "气血上限": 1000, "精神上限": 1000,
        "神魂上限": 1000, "速度": 100, "防御": 0, "闪避率": 0,
        "命中率": 10000, "暴击率": 0,
    }, health=1000, spirit=1000, soul=1000)
    values.update(kwargs)
    return CombatantSpec(**values)


def _run(core, left, right, limit=3, **kwargs):
    return asyncio.run(core.combat.execute(CombatRequest(
        tuple(left), tuple(right), seed=19, action_limit=limit,
        report=CombatReportSpec(), **kwargs)))


@pytest.mark.parametrize("health,soul", [(0,1000),(1000,0)])
def test_initial_dead_side_does_not_take_action(services, health, soul):
    result = _run(services.core, [_unit("zero-left", health=health, soul=soul)], [_unit("zero-right")])
    assert result.actions == 0 and result.winner_side == "right" and not result.draw
    assert sum(e.kind == "战斗结束" for e in result.events) == 1


def test_both_dead_and_action_limit_are_draws(services):
    core = services.core
    dead = _run(core, [_unit("dead-left", health=0)], [_unit("dead-right", soul=0)])
    assert dead.actions == 0 and dead.draw
    result = _run(core, [_unit("limit-left")], [_unit("limit-right")], limit=3)
    assert result.actions == 3 and result.draw and result.winner_id is None
    assert sum(e.kind == "行动结束" for e in result.events) == 3
    assert result.events[-1].kind == "战斗结束"


def _killer():
    actor = _unit("killer")
    return replace(actor, attributes={**actor.attributes, "力量": 100000, "速度": 300},
                   tactic=({"行动": "普通攻击", "目标": {"能力": "选择目标", "范围": "敌方",
                            "排序": ["血气比例从低到高"], "数量": 1}},))


def test_real_revival_prevents_final_kill_from_ending_side(services):
    core = services.core
    pill = core.medicine.prepared_status(core.medicine.battle("120023", "01"))
    support = _unit("support", counts_for_victory=False, prepared_statuses=(pill,))
    result = _run(core, [_killer()], [_unit("victim", health=1), support], limit=1)
    revived = result.right_results[0]
    assert revived.alive and revived.health == 350 and revived.soul == 350
    assert result.draw and result.actions == 1
    kinds = [event.kind for event in result.events]
    assert kinds.index("死亡后") < kinds.index("复活后") < kinds.index("战斗结束")
    assert not any(e.kind == "击杀后" and e.target_combatant_id == revived.id for e in result.events)
