"""判据 战斗-187｜伤害恢复资源边界

域：战斗 / 资源
规则来源：恢复只增加资源；伤害转移保持原资源；真实伤害跳过格挡。
判什么：三资源及护盾满额/超额恢复不倒扣；神魂转移不误扣血气；强制格挡不能影响真实伤害。
不判什么：减伤、吸血和伤害前改写的新口径仍待用户裁定。
覆盖：见 COVERS。
反例：恢复触发负数治疗，转移神魂变成血气伤害，真实伤害被强制格挡。
"""
import random

import pytest

from game.core.combat.damage import DamageRequest
from game.core.combat.models import BattleContext, Fighter, StatusState

COVERS = ("game/core/combat/", "data/战斗/定义/事件.json")
ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    def unit(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "攻击": 100, "神识": 100, "力量": 100,
            "血气上限": 1000, "气血上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "护盾上限": 100, "防御": 0,
            "伤害加成": 100, "伤害减免": 0, "格挡减伤": 90,
            "护盾强度": 100, "护盾加成": 100, "受盾加成": 100,
        }, health=1000, spirit=1000, soul=1000)
    actor, target = unit("actor", 0), unit("target", 1)
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor], [target]
    context.rebuild_indexes()
    return engine, context, actor, target


@pytest.mark.parametrize("resource,field", [("血气", "health"), ("精神", "spirit"),
                                            ("神魂", "soul"), ("护盾", "shield")])
@pytest.mark.parametrize("initial", [950, 1000, 1200])
def test_recovery_never_removes_existing_resource(services, resource, field, initial):
    engine, context, actor, target = _scene(services)
    maximum = engine._resource_values(target, resource)[1]
    initial = initial * maximum / 1000
    setattr(target, field, initial)
    assert engine._ability_recover_resource(context, actor, target,
                                           {"资源": resource, "数值": 100}, 1)
    expected = max(initial, maximum)
    assert getattr(target, field) == expected
    events = [e for e in context.events if e.kind == "资源变化后"]
    assert len(events) == 1
    assert events[0].amount == expected - initial
    assert events[0].values["变化后数值"] == getattr(target, field)


@pytest.mark.parametrize("resource,field", [("血气", "health"), ("神魂", "soul")])
def test_transfer_preserves_damage_resource(services, resource, field):
    engine, context, actor, target = _scene(services)
    actor.statuses.append(StatusState.from_dict({"名称": "转移实验", "持续单位": "整场战斗",
        "监听": [{"能力": "监听事件", "事件": "造成伤害前", "阵营关系": "任意",
                  "每场战斗最多触发": 1, "效果": [{"能力": "转移伤害", "数值": 30,
                  "目标": {"能力": "选择目标", "范围": "自身"}}]}]}))
    engine._apply_damage(context, actor, target, 100, resource=resource,
                         can_critical=False, can_block=False)
    assert getattr(actor, field) == 970
    assert getattr(target, field) == 930
    untouched = "soul" if field == "health" else "health"
    assert getattr(actor, untouched) == getattr(target, untouched) == 1000
    events = [e for e in context.events if e.kind == "造成伤害后"]
    assert sorted(e.amount for e in events) == [30, 70]
    assert all(e.values["资源"] == resource for e in events)


def test_true_damage_ignores_forced_block(services):
    engine, context, actor, target = _scene(services)
    seen = []
    def judge(kind, chance, roll):
        seen.append(kind)
        return True
    result = engine.damage.resolve(DamageRequest(100, "真实测试", defense_rule="真实",
                                   can_critical=False, can_block=True),
                                   source=actor, target=target, rng=context.rng, judge=judge)
    assert not result.blocked
    assert "格挡" not in seen
    assert result.health_damage == 100
