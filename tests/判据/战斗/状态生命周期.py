"""判据 战斗-183｜状态生命周期

域：战斗 / 状态
规则来源：普通状态按承受者行动扣时，移除后事件观察已移除事实；交互共用准入和叠加。
判什么：五种叠加、来源/构筑隔离、到期回调、零层/零时长、复制转移、形态到期和撤销恢复。
不判什么：不改普通状态以外的兵势、长期伤势或持久存档。
覆盖：见 COVERS。
反例：到期回调新状态当轮被扣光，或转移失败先删原状态。
"""
import random

import pytest

from game.core.combat.models import BattleContext, Fighter, StatusState

COVERS = ("game/core/combat/", "文档/设计/战斗形态与监听边界.md")
ALWAYS = False


def _pair(services):
    engine = services.core.combat._require_engine()
    def actor(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "气血上限": 1000, "血气上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "力量": 10, "防御": 0,
        }, health=1000, spirit=1000, soul=1000)
    source, target = actor("status-source", 0), actor("status-target", 1)
    context = BattleContext(random.Random(9), source, target, {}, engine=engine)
    context.left_team = [source]
    context.right_team = [target]
    context.rebuild_indexes()
    return engine, context, source, target


@pytest.mark.parametrize("mode,stacks,duration", (
    ("不叠加", 1, 2), ("刷新持续", 1, 4), ("延长持续", 1, 6),
    ("增加层数", 3, 2), ("增加层数并刷新", 3, 4),
))
def test_stacking_modes(services, mode, stacks, duration):
    engine, context, source, target = _pair(services)
    definition = {"名称": "叠加核对", "剩余行动": 2, "层数上限": 3, "重复方式": mode}
    engine._ability_add_status(context, source, target, {"状态": definition}, 1)
    engine._ability_add_status(context, source, target,
        {"状态": {**definition, "剩余行动": 4, "层数": 2}}, 1)
    assert len(target.statuses) == 1
    assert (target.statuses[0].stacks, target.statuses[0].remaining_turns) == (stacks, duration)


def test_status_scope_preserves_source_and_build(services):
    engine, context, source, target = _pair(services)
    effect = {"状态": {"名称": "来源核对", "剩余行动": 3,
        "叠加范围": "按效果来源分组", "重复方式": "增加层数", "层数上限": 3}}
    context.current_build_instance = "build-a"
    engine._ability_add_status(context, source, target, effect, 1)
    engine._ability_add_status(context, target, target, effect, 1)
    context.current_build_instance = "build-b"
    engine._ability_add_status(context, source, target, effect, 1)
    assert {(s.source, s.build_instance) for s in target.statuses} == {
        (source.id, "build-a"), (target.id, "build-a"), (source.id, "build-b")}


def test_expiry_callbacks_keep_new_status_and_observe_removal(services, monkeypatch):
    engine, context, source, target = _pair(services)
    source.statuses.append(StatusState.from_dict({"名称": "即将到期", "剩余行动": 1, "属性": {"防御": 8}}))
    source.statuses.append(StatusState.from_dict({"名称": "到期观察", "持续单位": "整场战斗", "监听": [{
        "能力": "监听事件", "事件": "移除状态后", "每场战斗最多触发": 1, "效果": [{
            "能力": "添加状态", "状态": {"名称": "到期新生", "剩余行动": 1},
            "目标": {"能力": "选择目标", "范围": "自身"}}]}]}))
    original = type(engine)._dispatch_event
    seen = []
    def observe(self, ctx, *, kind, source, target, **kwargs):
        if kind == "移除状态后" and kwargs.get("values", {}).get("状态") == "即将到期":
            seen.append((any(s.name == "即将到期" for s in target.statuses), target.value("防御")))
        return original(self, ctx, kind=kind, source=source, target=target, **kwargs)
    monkeypatch.setattr(type(engine), "_dispatch_event", observe)
    engine._advance_lifecycles(context, source)
    assert seen == [(False, 0)]
    newborn = next(s for s in source.statuses if s.name == "到期新生")
    assert newborn.remaining_turns == 1
    engine._advance_lifecycles(context, source)
    assert all(s.name != "到期新生" for s in source.statuses)


@pytest.mark.parametrize("ability,amount_key", (("修改状态持续", "持续数值"), ("修改状态层数", "层数")))
def test_zero_removes_immediately_and_emits_once(services, ability, amount_key):
    engine, context, source, target = _pair(services)
    target.statuses.append(StatusState.from_dict({"名称": "归零核对", "剩余行动": 2, "属性": {"防御": 8}}))
    effect = {
        "能力": ability, "方式": "减少", amount_key: 2,
        "状态": {"能力": "选择状态", "名称": "归零核对"},
    }
    if ability == "修改状态层数":
        effect["不足时是否失败"] = False
    assert engine._execute_mechanism(context, source, target, effect, 1)
    assert not target.statuses and target.value("防御") == 0
    assert sum(e.kind == "移除状态后" for e in context.events) == 1


def test_whole_battle_status_ignores_action_duration_changes(services):
    engine, context, source, target = _pair(services)
    target.statuses.append(StatusState.from_dict({"名称": "整场核对", "持续单位": "整场战斗"}))
    engine._ability_modify_status_duration(context, source, target, {
        "方式": "减少", "持续数值": 99, "状态": {"能力": "选择状态", "名称": "整场核对"}}, 1)
    engine._advance_lifecycles(context, target)
    assert target.statuses[0].remaining_turns == 1


def test_copy_and_transfer_share_control_admission_and_stacking(services):
    engine, context, source, target = _pair(services)
    original = StatusState.from_dict({"名称": "复制控制", "剩余行动": 4, "是否控制": True,
        "行动限制": ["技能"], "来源": "original-owner", "构筑实例": "original-build",
        "百分比属性": {"防御": -5}, "重复方式": "增加层数", "层数上限": 3})
    source.statuses.append(original)
    effect = {"状态": {"能力": "选择状态", "名称": original.name,
        "目标": {"能力": "选择目标", "范围": "自身"}},
        "接收目标": {"能力": "选择目标", "范围": "敌方"}}
    target.attributes["控制抵抗率"] = 100
    assert not engine._ability_transfer_status(context, source, target, effect, 1)
    assert source.statuses[0] is original and not target.statuses
    target.attributes.update({"控制抵抗率": 0, "韧性": 50})
    for _ in range(2):
        assert engine._ability_copy_status(context, source, target, effect, 2)
    assert len(target.statuses) == 1
    received = target.statuses[0]
    assert (received.stacks, received.remaining_turns) == (2, 2)
    assert received.source == "original-owner" and received.build_instance == "original-build"
    assert received.percentage_modifiers == {"防御": -5}
    assert original.remaining_turns == 4
    assert engine._ability_transfer_status(context, source, target, effect, 1)
    assert not source.statuses and target.statuses[0].stacks == 3
    assert any(e.kind == "移除状态后" and e.source_id == source.id for e in context.events)


def test_form_expiry_uses_form_event_and_restores_attributes(services):
    engine, context, source, target = _pair(services)
    engine._ability_switch_form(context, source, source, {
        "形态": "限时形态", "持续行动": 1, "属性变化": {"力量": 10},
        "目标": {"能力": "选择目标", "范围": "自身"}}, 1)
    engine._expire_form(context, source)
    assert source.form == "本相" and source.attributes["力量"] == 10
    assert [e.kind for e in context.events].count("形态切换后") == 2
    assert not any(e.kind == "行动开始" for e in context.events)


def test_action_checkpoint_restores_status_metadata_and_values(services):
    engine, context, source, target = _pair(services)
    state = StatusState.from_dict({"名称": "撤销核对", "层数": 2, "层数上限": 3,
        "剩余行动": 4, "是否控制": True, "行动限制": ["技能"],
        "属性": {"防御": 8}, "百分比属性": {"防御": 5}, "重复方式": "增加层数"})
    target.statuses.append(state)
    checkpoint = engine._transaction_snapshot(context)
    state.stacks = 1
    state.remaining_turns = 1
    target.statuses.clear()
    engine._restore_transaction(context, checkpoint)
    restored = target.statuses[0]
    assert (restored.stacks, restored.remaining_turns, restored.is_control) == (2, 4, True)
    result = engine._status_result(restored).to_dict()
    assert result["百分比属性"] == {"防御": 5}
    assert StatusState.from_dict(result).repeat_mode == "增加层数"


def test_source_death_removes_only_source_bound_statuses(services):
    engine, context, source, target = _pair(services)
    for name, bound in (("随来源退场", True), ("独立持续", False)):
        assert engine._ability_add_status(context, source, target, {
            "状态": {"名称": name, "剩余行动": 3, "来源退场时移除": bound,
                     "属性": {"防御": 4}},
        }, 1)
    engine._apply_damage(context, target, source, 2000,
                         ignore_defense=True, can_critical=False, can_block=False)
    assert not source.alive
    assert [state.name for state in target.statuses] == ["独立持续"]
    assert target.value("防御") == 4
    assert sum(event.kind == "死亡后" for event in context.events) == 1
    assert any(event.kind == "移除状态后" and event.values.get("原因") == "来源退场"
               for event in context.events)


def test_one_action_control_expires_after_blocking_current_action(services):
    engine, context, source, target = _pair(services)
    source.statuses.append(StatusState.from_dict({
        "名称": "行动时序核对", "剩余行动": 1,
        "是否控制": True, "行动限制": ["行动"],
    }))
    engine._take_action(context, source)
    assert not source.statuses
    assert any(event.kind == "行动跳过后" for event in context.events)
    assert not any(event.kind == "普通攻击前" for event in context.events)
    engine._take_action(context, source)
    assert any(event.kind == "普通攻击前" for event in context.events)
