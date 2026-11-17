"""判据 战斗-192｜终局收尾边界

域：战斗 / 终局
规则来源：双命线、全场主行动上限、行动完整收尾与复活后重判胜负。
判什么：开场零命线、双灭/上限平局、非胜负单位、最后一击后的行动结束及复活。
不判什么：不比较构筑强度，不判玩法资产奖励。
覆盖：见 COVERS。
反例：最后一击立即返回漏掉行动结束，或仍有属从就不结束。
"""
import asyncio
from dataclasses import replace

import pytest

from game.core.combat import CombatantSpec, CombatRequest, CombatReportSpec, CombatFormationSpec

COVERS = ("game/core/combat/",)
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


@pytest.mark.parametrize("health,soul", [(0,1000),(1000,0),(0,0)])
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


def test_non_victory_survivor_cannot_keep_dead_side_in_battle(services):
    result = _run(services.core, [_unit("main-left", health=0),
        _unit("aux-left", counts_for_victory=False)], [_unit("main-right")])
    assert result.actions == 0 and result.left_results[1].alive
    assert result.winner_side == "right"


def _killer():
    actor = _unit("killer")
    return replace(actor, attributes={**actor.attributes, "力量": 100000, "速度": 300},
                   tactic=({"行动": "普通攻击", "目标": {"能力": "选择目标", "范围": "敌方",
                            "排序": ["血气比例从低到高"], "数量": 1}},))


def test_last_kill_finishes_action_end_before_final_draw(services):
    end_status = {"名称": "终局行动结束核对", "持续单位": "整场战斗", "监听": [{
        "能力": "监听事件", "事件": "行动结束", "每场战斗最多触发": 1,
        "效果": [{"能力": "设置资源", "资源": "血气", "数值": 0, "目标": "自身"}]}]}
    result = _run(services.core, [replace(_killer(), statuses=(end_status,))],
                  [_unit("victim", health=1)])
    assert result.actions == 1 and result.draw
    assert not result.left.alive and not result.right.alive
    kinds = [event.kind for event in result.events]
    assert kinds.count("死亡后") == 2
    assert kinds.index("行动结束") < kinds.index("战斗结束")
    assert all(not e.kind.startswith("行动") for e in result.events[kinds.index("战斗结束")+1:])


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


def test_terminal_notification_agrees_with_immutable_final_outcome(services):
    status = {"名称": "终局通知核对", "持续单位": "整场战斗", "监听": [{
        "能力": "监听事件", "事件": "战斗结束", "每场战斗最多触发": 1,
        "效果": [{"能力": "设置资源", "资源": "血气", "数值": 0, "目标": "自身"}]}]}
    result = _run(services.core, [_unit("end-left", statuses=(status,))], [_unit("end-right")], limit=1)
    terminal = next(e for e in result.events if e.kind == "战斗结束")
    assert (terminal.values["结果"] == "未分胜负") == result.draw
    assert result.events[-1].kind == "战斗结束"


def test_reflection_after_last_hit_can_make_both_sides_lose(services):
    victim = _unit("reflect-victim", health=100)
    victim = replace(victim, attributes={**victim.attributes, "反伤率": 100})
    result = _run(services.core, [replace(_killer(), health=1)], [victim])
    assert result.draw and result.actions == 1
    assert not result.left.alive and not result.right.alive
    assert sum(e.kind == "死亡后" for e in result.events) == 2
    assert result.events[-1].kind == "战斗结束"


def test_formation_on_last_allowed_action_is_included_in_winner(services):
    result = _run(services.core, [_unit("formation-left")], [_unit("formation-right", soul=1)],
        limit=12, left_formations=(CombatFormationSpec("530010", "黄品", target_policy="前排"),))
    assert result.actions == 12 and result.winner_side == "left"
    assert result.right.soul == 0
    kinds = [e.kind for e in result.events]
    assert kinds.index("阵法轮转后") < kinds.index("战斗结束")


@pytest.mark.parametrize("mode", ("事件窗口", "结果窗口"))
def test_last_hit_response_rechecks_dead_target_and_finishes_window(services, monkeypatch, mode):
    engine = services.core.combat._require_engine()
    build = engine._build_fighter
    def with_listener(snapshot):
        actor = build(snapshot)
        if actor.id == "killer":
            actor.passives.append({"节点": {"能力": "监听事件", "事件": "造成伤害后",
                "响应方式": mode, "响应ID": 100, "每场战斗最多触发": 1,
                "效果": [{"能力": "设置资源", "资源": "血气", "数值": 0, "目标": "自身"}]},
                "来源类别": "真意", "监听键": "terminal-target-check"})
        return actor
    monkeypatch.setattr(engine, "_build_fighter", with_listener)
    result = _run(services.core, [_killer()], [_unit("victim", health=1)])
    # 联锁规则要求目标在结算时存活；死亡目标的响应失效，但不截断行动收尾。
    assert result.winner_side == "left" and result.left.alive
    assert result.actions == 1
    assert any(e.kind == "行动结束" for e in result.events)
    assert result.events[-1].kind == "战斗结束"
