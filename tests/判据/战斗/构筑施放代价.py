"""判据 战斗-180｜构筑施放代价

域：战斗 / 构筑装配
规则来源：群体技能按基础＋每目标×声明目标数计费；主动轮询与应对使用同一代价、冷却规则。
判什么：正式群体卡全量装配与真实扣费，精神不足跳过、应对不进轮询，触发时扣费落冷却。
不判什么：不判群体技能强弱，不用实际敌人数替代声明目标数。
覆盖：见 COVERS。
反例：每目标代价未装配导致只扣基础，或应对触发免费且无冷却。
"""
import asyncio
from dataclasses import replace

import pytest

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest

COVERS = ("game/core/combat/", "data/战斗/内容/功法/", "文档/设计/群体伤害.md")
ALWAYS = False


def _actor(build=(), **kwargs):
    return CombatantSpec(id="cost-actor", name="代价核对", attributes={
        "力量": 100, "气血上限": 1e7, "血气上限": 1e7, "神魂上限": 1e7,
        "精神上限": 10000, "速度": 100, "命中率": 100, "暴击率": 0,
        "连击率": 0, "反击率": 0, "普通攻击威力": 100,
    }, health=1e7, soul=1e7, spirit=10000, attack_ratio=1, build=build, **kwargs)


def _target():
    return replace(_actor(), id="cost-target", name="木桩",
                   attributes={**_actor().attributes, "力量": 0, "速度": 1})


def test_all_group_cost_fields_are_assembled(services, data_service):
    combat = services.core.combat
    engine = combat._require_engine()
    seen = []
    for cid, card in data_service.entities("功法").items():
        for index, node in enumerate(card["能力"]):
            if not node.get("每目标精神消耗"):
                continue
            fighter = engine._build_fighter(combat._runtime_snapshot(
                _actor((CombatBuildRef("功法", cid, cid),))))
            skill = next(s for s in fighter.skills if s.ability_order == index)
            expected = node.get("精神消耗", 0) + node["每目标精神消耗"] * node["群体目标数"]
            assert engine._skill_spirit_cost(fighter, skill) == expected, cid
            fighter.attributes["精神消耗修正"] = 25
            assert engine._skill_spirit_cost(fighter, skill) == pytest.approx(expected * .75), cid
            fighter.spirit = expected * .75 - .01
            assert engine._next_skill_from_cursor(fighter) is None
            seen.append(cid)
    assert len(seen) == 13


def test_real_group_cast_charges_declared_targets(services):
    source = _actor((CombatBuildRef("功法", "400202", "group-cost"),))
    result = asyncio.run(services.core.combat.execute(
        CombatRequest((source,), (_target(),), seed=9, action_limit=1)))
    casts = [e for e in result.events if e.kind == "技能施放后" and e.source_id == source.id]
    assert len(casts) == 1
    assert casts[0].values["技能"] == "连珠箭"
    # 场上只有一敌，仍按声明的两目标收费：基础1＋每目标1×2。
    assert casts[0].values["精神消耗"] == 3


def test_multiple_active_skills_advance_cursor(services):
    source = _actor(tuple(CombatBuildRef("功法", cid, cid)
                          for cid in ("400101", "400102", "400103")))
    result = asyncio.run(services.core.combat.execute(
        CombatRequest((source,), (_target(),), seed=9, action_limit=6)))
    casts = [e.values["技能"] for e in result.events
             if e.kind == "技能施放后" and e.source_id == source.id]
    assert casts[:4] == ["左勾拳", "右勾拳", "左勾拳", "右勾拳"], casts


def test_reactive_skill_uses_cost_cooldown_and_never_polls(services):
    combat = services.core.combat
    source = _actor((CombatBuildRef("功法", "400103", "reactive-cost"),))
    engine = combat._require_engine()
    fighter = engine._build_fighter(combat._runtime_snapshot(source))
    skill = next(s for s in fighter.skills if s.source_id == "400103")
    assert not skill.polling
    assert engine._next_skill_from_cursor(fighter) is None
    # 该正式应对观察敌方闪避；必闪木桩稳定制造触发条件。
    target = replace(_target(), attributes={**_target().attributes, "闪避率": 100})
    result = asyncio.run(combat.execute(CombatRequest((source,), (target,), seed=9, action_limit=12)))
    casts = [e for e in result.events if e.kind == "技能施放后"
             and e.values.get("技能") == "拍浪二连"]
    assert casts
    # 战报记录白名单不含行动类型；应对身份由上面的真实轮询检查保证。
    assert all(e.values.get("精神消耗") == 1 for e in casts)
    turns = [e.turn for e in casts]
    assert len(turns) == len(set(turns))
    assert all(b - a >= 2 for a, b in zip(turns, turns[1:]))
