"""判据 战斗-181｜实例品级倍率

域：战斗 / 构筑装配
规则来源：实例品级传入主动、被动和真意，数值按原子协议缩放。
判什么：实战事件窗口、结果窗口和链外监听的状态固定值；应对触发不重复乘品级。
不判什么：不将倍率套到次数、冷却或不支持缩放的字段。
覆盖：见 COVERS。
反例：圣品真意仍加10速度，或圣品应对被同卡监听放大到四倍。
"""
import asyncio
from dataclasses import replace

import pytest

from game.core.combat import CombatBuildRef, CombatantSpec, CombatRequest
from game.core.combat.models import copy_definition

COVERS = ("game/core/combat/", "data/基础/定义/品级.json")
ALWAYS = False


def _actor(build=()):
    return CombatantSpec(id="grade-source", name="倍率核对", attributes={
        "力量": 100, "气血上限": 1e7, "血气上限": 1e7, "神魂上限": 1e7, "精神上限": 10000,
        "速度": 100, "命中率": 100, "暴击率": 0, "连击率": 0, "反击率": 0,
        "普通攻击威力": 100,
    }, health=1e7, soul=1e7, spirit=10000, attack_ratio=1, soul_ratio=1, build=build)


def _target():
    source = _actor()
    return replace(source, id="grade-target", name="木桩",
                   attributes={**source.attributes, "力量": 0, "速度": 1})


@pytest.mark.parametrize("route", ("事件窗口", "结果窗口", "链外监听"))
def test_passive_grade_reaches_actual_effect(services, monkeypatch, route):
    combat = services.core.combat
    engine = combat._require_engine()
    values = []
    original = type(engine)._run_effects

    def observe(self, context, source, target, effects, multiplier, **kwargs):
        result = original(self, context, source, target, effects, multiplier, **kwargs)
        if context.current_build_instance == "grade-intent":
            values.extend(s.modifiers["速度"] for s in source.statuses if s.name == "先手")
        return result

    monkeypatch.setattr(type(engine), "_run_effects", observe)
    for factor in (1, 2):
        source = combat._runtime_snapshot(_actor((CombatBuildRef(
            "真意", "410101", "grade-intent", power_multiplier=factor),)))
        card = copy_definition(source.techniques[0])
        listener = card["能力"][0]["效果"][0]
        # 以正式卡为固定输入，仅更换入口，逐条执行三种派发路径。
        if route == "结果窗口":
            listener["事件"] = "造成伤害后"
            listener["观察角色"] = "来源"
            listener["响应方式"] = route
        elif route == "链外监听":
            card["来源类别"] = "器律"
            listener.pop("响应ID")
            listener.pop("响应方式")
        before = len(values)
        engine.simulate_teams(left=(replace(source, techniques=(card,)),),
            right=(combat._runtime_snapshot(_target()),), medicine_definitions={},
            medicine_selection_strategy="", seed=9, action_limit=2)
        assert len(values) > before, route
        assert all(value == 10 * factor for value in values[before:]), (route, values)


def test_triggered_skill_uses_own_grade_once(services, monkeypatch):
    combat = services.core.combat
    engine = combat._require_engine()
    original = type(engine)._run_skill_effects
    casts = []

    def observe(self, context, source, target, skill, multiplier):
        if skill.source_id == "400103":
            casts.append((skill.multiplier, multiplier))
        return original(self, context, source, target, skill, multiplier)

    monkeypatch.setattr(type(engine), "_run_skill_effects", observe)
    source = _actor((CombatBuildRef("功法", "400103", "grade-response", power_multiplier=2),))
    target = replace(_target(), attributes={**_target().attributes, "闪避率": 100})
    result = asyncio.run(combat.execute(CombatRequest((source,), (target,), seed=9, action_limit=12)))
    assert casts and all(own * incoming == 2 for own, incoming in casts)
    events = [e for e in result.events if e.kind == "技能施放后" and e.values.get("技能") == "拍浪二连"]
    assert events and all(e.values["精神消耗"] == 1 for e in events)
