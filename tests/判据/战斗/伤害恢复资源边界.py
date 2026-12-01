"""判据 战斗-187｜伤害恢复资源边界

域：战斗
规则来源：当前领域说明与事务、资源安全边界。
判什么：验证实际伤害、恢复、控制与战斗防失控底线。
不判什么：文案、数量、命名、单卡细节与玩法平衡，由说明交叉核对。
覆盖：COVERS 仅声明本文件实际执行的路径。
"""


import random
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


import pytest


from plugins.xiuxian.game.core.combat.damage import DamageEngine, damage_form_policy
from plugins.xiuxian.game.core.combat.report import _detail_text
from plugins.xiuxian.game.core.combat.models import BattleContext, Fighter, RuntimeCombatantSnapshot


COVERS = ('plugins/xiuxian/game/core/combat/', 'plugins/xiuxian/data/战斗/定义/事件.json')


ALWAYS = False


def _scene(services):
    engine = services.core.combat._require_engine()
    def unit(uid, side):
        return Fighter(id=uid, name=uid, side=side, attributes={
            "攻击": 100, "神识": 100, "力量": 100,
            "血气上限": 1000, "神魂上限": 1000,
            "精神上限": 1000, "护盾上限": 100, "防御": 0,
            "伤害加成": 100, "伤害减免": 0, "格挡减伤": 90,
            "护盾强度": 100, "护盾加成": 100, "受盾加成": 100,
        }, health=1000, spirit=1000, soul=1000)
    actor, target = unit("actor", 0), unit("target", 1)
    context = BattleContext(random.Random(1), actor, target, {}, engine=engine)
    context.left_team, context.right_team = [actor], [target]
    context.rebuild_indexes()
    return engine, context, actor, target


class _ReportCatalog:
    percent_details = frozenset()
    multiplier_details = frozenset({"五行倍率", "暴击倍率"})


def test_five_element_multiplier_is_reported_as_percent() -> None:
    assert _detail_text("五行倍率", 1.15, _ReportCatalog()) == "115%"
    assert _detail_text("暴击倍率", 1.5, _ReportCatalog()) == "1.5 倍"


def test_element_multiplier_is_independent_final_damage(services):
    def hit(
        damage_bonus: float, element_multiplier: float, defense_rule: str = "普通"
    ) -> float:
        engine, context, actor, target = _scene(services)
        actor.attributes["伤害加成"] = damage_bonus
        target.attributes["防御"] = 300
        result = engine._apply_damage(
            context, actor, target, 100,
            defense_rule=defense_rule,
            can_critical=False, can_block=False,
            element_multiplier=element_multiplier,
        )
        return result.health_damage

    base = hit(100, 1.0)
    assert hit(100, 1.2) == pytest.approx(base * 1.2)
    # 20% 自身增伤 × 五行 1.2 = 1.44；五行是独立规则乘区。
    assert hit(120, 1.2) == pytest.approx(base * 1.44)
    true_base = hit(100, 1.0, "真实")
    assert hit(120, 1.2, "真实") == pytest.approx(true_base * 1.2)


def test_damage_form_policy_is_centralized():
    direct = damage_form_policy("直接")
    assert direct.output_multiplier and direct.minimum_damage
    assert direct.lifesteal and direct.reflect
    for form in ("双资源", "溢出", "转移"):
        policy = damage_form_policy(form)
        assert not policy.output_multiplier
        assert not policy.minimum_damage
        assert not policy.lifesteal
        assert not policy.reflect
    reflect_form = damage_form_policy("反伤")
    assert reflect_form.output_multiplier and reflect_form.minimum_damage
    assert not reflect_form.lifesteal and not reflect_form.reflect
    unknown = damage_form_policy("未登记形式")
    assert unknown.output_multiplier and unknown.minimum_damage
    assert not unknown.lifesteal and not unknown.reflect


def test_damage_resolution_records_shield_and_health_landing(services):
    engine, context, actor, target = _scene(services)
    target.shield = 30
    result = engine._apply_damage(
        context, actor, target, 100, can_critical=False, can_block=False
    )
    assert result.hit and not result.critical and not result.blocked
    assert result.shield_damage == 30
    assert result.health_damage == 70
    assert result.health_after == 930
    assert result.actual_damage == 100


def test_damage_resolution_applies_minimum_damage(services):
    engine, context, actor, target = _scene(services)
    target.attributes["防御"] = 1_000_000
    result = engine._apply_damage(
        context, actor, target, 100, can_critical=False, can_block=False
    )
    assert result.health_damage == 1
    assert result.health_after == 999


def test_damage_resolution_records_overkill(services):
    engine, context, actor, target = _scene(services)
    target.health = 10
    result = engine._apply_damage(
        context, actor, target, 100, can_critical=False, can_block=False
    )
    assert result.health_damage == 10
    assert result.health_after == 0
    assert result.overkill > 0
    assert result.actual_damage == 10


@pytest.mark.parametrize("reduction,expected", [(80, 20), (90, 20), (-50, 150)])
def test_percent_reduction_is_independent_multiplier(services, reduction, expected):
    engine, context, actor, target = _scene(services)
    target.attributes["伤害减免"] = reduction
    result = engine._apply_damage(context, actor, target, 100, can_critical=False, can_block=False)
    assert result.health_damage == pytest.approx(expected)


def test_parallel_battles_keep_their_own_damage_multiplier(services, monkeypatch):
    engine = services.core.combat._require_engine()
    synchronize = Barrier(2, timeout=5)
    attributes = {"血气上限": 1000, "神魂上限": 1000, "精神上限": 1000}
    left = RuntimeCombatantSnapshot("left", "left", attributes)
    right = RuntimeCombatantSnapshot("right", "right", attributes)
    base = float(engine.catalog.damage_rules.get("输出倍率", 100)) / 100
    multipliers = iter((50, 150))

    def deal_damage(context, _action_limit):
        synchronize.wait()
        engine._apply_damage(
            context, context.left, context.right, 100,
            ignore_defense=True, can_critical=False, can_block=False,
        )

    def make_damage():
        rules = dict(engine.catalog.damage_rules)
        rules["输出倍率"] = base * next(multipliers)
        return DamageEngine(rules, engine.catalog.attributes)

    def simulate():
        return engine.simulate_teams(
            left=(left,), right=(right,), medicine_definitions={},
            medicine_selection_strategy="", seed=1, action_limit=1,
        ).right.health

    monkeypatch.setattr(engine, "_battle_damage", make_damage)
    monkeypatch.setattr(engine, "_run_action_loop", deal_damage)
    with ThreadPoolExecutor(max_workers=2) as pool:
        battles = [pool.submit(simulate) for _ in range(2)]
        assert sorted(battle.result() for battle in battles) == pytest.approx(
            [1000 - 150 * base, 1000 - 50 * base]
        )


@pytest.mark.parametrize("resource,field,attribute", [("血气", "health", "吸血率"),
    ("神魂", "soul", "神魂吸血率")])
def test_skill_lifesteal_excludes_shield_and_overkill(services, resource, field, attribute):
    engine, context, actor, target = _scene(services)
    setattr(actor, field, 500)
    setattr(target, field, 40)
    target.shield = 60
    actor.attributes[attribute] = 20
    actor.attributes["全能吸血率"] = 10
    engine._ability_damage(context, actor, target, {"资源": resource, "数值": 200,
        "吸血比例": 20, "能否暴击": False, "能否格挡": False}, 1)
    assert getattr(actor, field) == 520


@pytest.mark.parametrize("multiplier,expected", [(1, (350, 350, 200)),
    (2, (700, 700, 400)), (10, (1000, 1000, 1000))])
def test_revival_scales_all_resources_and_caps(services, multiplier, expected):
    engine, context, actor, target = _scene(services)
    engine._ability_add_status(context, actor, target, {"状态": {
        "名称": "禁疗", "控制类型": "禁疗", "剩余行动": 2}}, 1)
    target.soul = 0
    assert engine._ability_revive(context, actor, target, {"血气百分比": 35,
        "精神百分比": 20, "目标": {"能力": "选择目标", "范围": "当前目标",
        "生存状态": "死亡"}}, multiplier)
    assert (target.health, target.soul, target.spirit) == expected
    event = next(e for e in context.events if e.kind == "复活后")
    assert event.values["精神实际数值"] == expected[2]
