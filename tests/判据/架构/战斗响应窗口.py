"""判据 战斗-响应窗口｜应对与应式同窗，极应对与极应式合法入链即封窗。

规则来源：文档/设计/连锁.md。
用最小监听表驱动真实事件派发与连锁，隔离技能数值。
"""

import random
from types import SimpleNamespace

import pytest

from plugins.xiuxian.game.core.combat.engine import BattleEngine
from plugins.xiuxian.game.core.combat.events import RESPONSE_FIRED, STANCE_FIRED
from plugins.xiuxian.game.core.combat.models import BattleContext, Fighter, ListenerEntry

COVERS = ("plugins/xiuxian/game/core/combat/chains.py",
          "plugins/xiuxian/game/core/combat/engine.py",
          "plugins/xiuxian/game/core/combat/mechanics.py")
ALWAYS = False
HIT = "受到伤害后"
NEXT = "恢复后"


def _battle(monkeypatch):
    engine = BattleEngine.__new__(BattleEngine)
    engine._attribute_defaults = {}
    engine._event_depth_limit = 10
    engine._event_names = {HIT, NEXT, RESPONSE_FIRED}
    engine.recorded_facts = None
    engine._response_provider = engine
    engine.catalog = SimpleNamespace(action_rules={"技能冷却": {"余数处理": "向上取整"}})
    left = Fighter("left", "左方", {}, health=100, spirit=10, soul=100)
    right = Fighter("right", "右方", {}, health=100, spirit=10, soul=100)
    context = BattleContext(random.Random(1), left, right, {}, engine=engine)
    listeners = {}
    context.listener_index = listeners
    context.listener_index_dirty = False
    monkeypatch.setattr(engine, "_listeners_for", lambda ctx, kind, *_: list(enumerate(listeners.get(kind, ()))))
    return engine, context, listeners


def _listener(owner, name, response_id, kind, *, window="事件窗口", cost=0, limit=1, cooldown=0):
    node = {"类型": kind, "响应ID": response_id, "响应方式": window,
            "阵营关系": "任意", "精神消耗": cost, "冷却行动": cooldown}
    category = "功法" if kind.endswith("应对") else "真意"
    return ListenerEntry((), owner, name, "", node, {}, (), 0, 0, (), True,
                         (owner.id, name), limit, 0, category, 1.0)


def _fire(engine, context, kind):
    engine._dispatch_event(context, kind=kind, source=context.left, target=context.right)


def _fired(context):
    return [event for event in context.events if event.kind in {RESPONSE_FIRED, STANCE_FIRED}]


@pytest.mark.parametrize("reaction_id,stance_id", [(10, 20), (20, 10)])
def test_same_event_uses_one_window_and_resolves_by_id(monkeypatch, reaction_id, stance_id):
    engine, context, listeners = _battle(monkeypatch)
    listeners[HIT] = (_listener(context.right, "回气", reaction_id, "应对"),
                      _listener(context.right, "补伤", stance_id, "应式"))
    resolutions = []
    result_batches = []

    def collect_batch(_ctx, merged):
        result_batches.append(merged)
        return ()

    engine._response_provider = SimpleNamespace(entries_for=collect_batch)

    def apply_effect(ctx, owner, target, *_args, **_kwargs):
        resolutions.append(ctx.current_ability)
        if ctx.current_ability == "回气":
            owner.spirit += 3
            ctx.record_atom_result({"来源": owner.id, "目标": owner.id, "结果": {"精神实际数值": 3}})
        else:
            target.health -= 5

    monkeypatch.setattr(engine, "_run_effects", apply_effect)
    with engine.root_chain(context):
        root_id = context.current_root_chain_id
        context.begin_result_batch("原伤害")
        context.record_atom_result({"来源": context.left.id, "目标": context.right.id,
                                    "结果": {"实际伤害": 7}})
        _fire(engine, context, HIT)
        _fire(engine, context, HIT)
        original = context.end_result_batch()
        assert original["结果"][0]["结果"] == {"实际伤害": 7}
        assert len(original["结果"]) == 1
        assert len(context.root_chains) == 1
    rows = _fired(context)
    assert [event.ability for event in rows] == resolutions
    assert resolutions == (["补伤", "回气"] if reaction_id < stance_id else ["回气", "补伤"])
    assert [event.values["链节"] for event in rows] == [2, 1]
    assert {event.values["链根"] for event in rows} == {root_id}
    assert len({event.values["链窗口编号"] for event in rows}) == 1
    assert len(result_batches) == 1
    assert result_batches[0]["链根"] == root_id
    assert result_batches[0]["结果"][0]["结果"] == {"精神实际数值": 3}
    assert (context.right.spirit, context.right.health) == (13, 95)


@pytest.mark.parametrize("extreme_kind", ["极应对", "极应式"])
def test_extreme_response_seals_only_its_window(monkeypatch, extreme_kind):
    engine, context, listeners = _battle(monkeypatch)
    listeners[HIT] = (_listener(context.right, "先入链", 10, "应式"),
                      _listener(context.right, "封链", 20, extreme_kind),
                      _listener(context.right, "被封", 30, "应对"))
    listeners[NEXT] = (_listener(context.right, "派生", 5, "应式"),)
    resolutions = []

    def apply_effect(ctx, *_args, **_kwargs):
        resolutions.append(ctx.current_ability)
        if ctx.current_ability == "封链":
            _fire(engine, ctx, NEXT)

    monkeypatch.setattr(engine, "_run_effects", apply_effect)
    with engine.root_chain(context):
        _fire(engine, context, HIT)
        assert resolutions == ["封链", "派生", "先入链"]
        root = context.root_chains[context.current_root_chain_id]
        parent, child = root.windows
        assert [link.entry.response_id for link in parent.links] == [10, 20]
        assert child.parent_window_id == parent.window_id
    rows = {event.ability: event for event in _fired(context)}
    sealed = rows["封链"]
    assert sealed.values["封链"] is True and sealed.values["极"] is True
    assert "挂起" not in sealed.values
    assert sealed.values["链窗口编号"] == rows["先入链"].values["链窗口编号"]
    assert "被封" not in rows


@pytest.mark.parametrize("blocked_by", ["精神", "冷却"])
def test_rejected_extreme_reaction_does_not_seal(monkeypatch, blocked_by):
    engine, context, listeners = _battle(monkeypatch)
    extreme = _listener(context.right, "极应对", 20, "极应对", cost=11 if blocked_by == "精神" else 0)
    if blocked_by == "冷却":
        context.right.cooldowns["应对:20"] = 1
    listeners[HIT] = (_listener(context.right, "先入链", 10, "应式"), extreme,
                      _listener(context.right, "仍可接入", 30, "应对"))
    monkeypatch.setattr(engine, "_run_effects", lambda *_args, **_kwargs: None)
    with engine.root_chain(context):
        _fire(engine, context, HIT)
        assert extreme.activation_key not in context.response_chain_counts
    assert [event.ability for event in _fired(context)] == ["仍可接入", "先入链"]


def test_reaction_cost_checked_before_admission_and_again_at_resolution(monkeypatch):
    engine, context, listeners = _battle(monkeypatch)
    cooldown = _listener(context.right, "冷却", 5, "应对")
    expensive = _listener(context.right, "负担不起", 6, "应对", cost=11)
    admitted = _listener(context.right, "入链后失效", 10, "应对", cost=8)
    stance = _listener(context.right, "先结算", 20, "应式")
    listeners[HIT] = (cooldown, expensive, admitted, stance)
    context.right.cooldowns["应对:5"] = 1
    monkeypatch.setattr(engine, "_run_effects", lambda _ctx, owner, *_args, **_kwargs: setattr(owner, "spirit", 2))
    with engine.root_chain(context):
        _fire(engine, context, HIT)
        assert context.response_chain_counts == {admitted.activation_key: 1, stance.activation_key: 1}
    assert [event.ability for event in _fired(context)] == ["先结算"]
    assert any(event.values.get("原因") == "应对冷却中或精神不足" for event in context.events)


def test_result_batch_uses_shared_response_rules(monkeypatch):
    engine, context, listeners = _battle(monkeypatch)
    listeners[NEXT] = (_listener(context.right, "有代价", 20, "应对", window="结果窗口", cost=3, cooldown=2),
                       _listener(context.right, "被动", 10, "应式", window="结果窗口"))
    monkeypatch.setattr(engine, "_run_effects", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(engine, "_ability_consume_resource", lambda _ctx, owner, _target, node, _grade: setattr(owner, "spirit", owner.spirit - node["数值"]) is None)
    with engine.root_chain(context):
        root_id = context.current_root_chain_id
        result = {"来源": context.left.id, "目标": context.right.id,
                  "事件类型": (NEXT,), "结果": {"实际数值": 4}}
        context.pending_results.append({"链根": root_id, "结果": (result,)})
        engine._drain_result_windows(context)
    rows = _fired(context)
    assert [event.ability for event in rows] == ["有代价", "被动"]
    assert {event.values["链窗口"] for event in rows} == {"结果"}
    assert {event.values["链根"] for event in rows} == {root_id}
    assert context.right.spirit == 7
    assert context.right.cooldowns["应对:20"] == 2
