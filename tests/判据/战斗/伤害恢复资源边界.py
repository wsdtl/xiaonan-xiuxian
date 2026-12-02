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
from plugins.xiuxian.game.core.combat.models import (
    BattleContext,
    Fighter,
    PreparedFormation,
    RuntimeCombatantSnapshot,
    Skill,
)


COVERS = (
    "plugins/xiuxian/game/core/combat/",
    "plugins/xiuxian/data/战斗/定义/事件.json",
    "plugins/xiuxian/data/战斗/定义/属性.json",
)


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


@pytest.mark.parametrize(("explicit_cap", "expected"), [(None, 2000), (0, 2000), (350, 3500), (600, 5000)])
def test_granted_shield_uses_recipient_capacity(services, explicit_cap, expected):
    engine, context, actor, target = _scene(services)
    target.side = actor.side
    context.left_team = [actor, target]
    context.right_team = []
    context.rebuild_indexes()
    target.attributes.pop("护盾上限")
    if explicit_cap is not None:
        target.attributes["护盾上限"] = explicit_cap
    snapshot = RuntimeCombatantSnapshot(
        "target", "target", dict(target.attributes), shield=6000,
    )
    assert engine._build_fighter(snapshot).shield == pytest.approx(expected)
    target.attributes = engine._normalize_attributes(target.attributes)
    target.limits = engine._effective_limits

    engine._ability_recover_resource(
        context, actor, target,
        {"资源": "护盾", "数值": 6000, "目标": {"能力": "选择目标", "范围": "其他己方"}},
        1,
    )

    assert target.shield == pytest.approx(expected)
    assert actor.shield == 0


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


def test_elemental_skill_preserves_judgement_input_and_multiplies_damage_once(services):
    engine, context, actor, target = _scene(services)
    actor.five_elements = {"火": 20}
    target.five_elements = {"金": 20}
    actor.attributes["伤害加成"] = 120
    actor.attributes["暴击率"] = 0
    target.attributes["格挡率"] = 0

    assert engine._ability_damage(
        context, actor, target, {"数值": 100, "属性构成": {"火": 100}}, 1.0
    )

    before_judgement = [
        event for event in context.events
        if event.kind in {"命中判定前", "暴击判定前", "格挡判定前"}
    ]
    assert [event.kind for event in before_judgement] == [
        "命中判定前", "暴击判定前", "格挡判定前",
    ]
    assert [event.amount for event in before_judgement] == pytest.approx([115, 115, 115])
    assert target.health == pytest.approx(1000 - 100 * 1.2 * 1.15)


def test_formation_rotation_bypasses_shield_and_preserves_carry_and_kill(services):
    engine, context, _, target = _scene(services)
    target.health, target.soul, target.shield = 30, 45, 60
    target.attributes["防御"] = 500
    following = Fighter(
        id="following", name="following", side=1, attributes=dict(target.attributes),
        health=1000, spirit=1000, soul=1000, shield=50,
    )
    context.right_team.append(following)
    context.rebuild_indexes()

    formation = engine.build(PreparedFormation(
        "attacker", "进攻阵", "黄品", 0, 0, 100, 100, 1, 1, target_policy="前排",
    ))
    defending = engine.build(PreparedFormation(
        "defender", "防守阵", "黄品", 1, 0, 20, 0, 1, 1, target_policy="前排",
    ))
    context.formations.extend((formation, defending))
    engine.deploy(context)
    context.action_number = formation.next_rotation
    rng_state = context.rng.getstate()

    engine._rotate_formations(context)
    engine._rotate_formations(context)

    assert defending.collapsed and defending.remaining_capacity == 0
    assert (target.health, target.soul, target.shield) == (0, 15, 60)
    assert (following.health, following.soul, following.shield) == (950, 950, 50)
    assert context.rng.getstate() == rng_state
    impacts = [event for event in context.events if event.kind == "阵法冲击后"]
    assert [(event.values["冲击目标"], event.values["冲击数值"]) for event in impacts] == [
        ("defender", 20), ("target", 30), ("following", 50),
    ]
    assert [(event.kind, event.target_combatant_id) for event in context.events
            if event.kind in {"死亡后", "击杀后"}] == [
        ("死亡后", target.id), ("击杀后", target.id),
    ]
    assert not {"命中判定前", "暴击判定前", "格挡判定前", "造成伤害前"} & {
        event.kind for event in context.events
    }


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


@pytest.mark.parametrize(
    ("defense", "effective_defense", "expected"),
    [(50, 50, 200 / 3), (0, 0, 100), (-50, -50, 400 / 3), (-150, -100, 150)],
)
def test_defense_can_cross_zero(services, defense, effective_defense, expected):
    engine, context, actor, target = _scene(services)
    target.attributes["防御"] = defense
    target.attributes = engine._normalize_attributes(target.attributes)
    target.limits = engine._effective_limits

    result = engine._apply_damage(
        context, actor, target, 100, can_critical=False, can_block=False
    )

    assert target.value("防御") == effective_defense
    assert result.health_damage == pytest.approx(expected)


@pytest.mark.parametrize(("defense", "expected"), [(50, 100), (-50, 400 / 3)])
def test_penetration_only_reduces_positive_defense(services, defense, expected):
    engine, context, actor, target = _scene(services)
    actor.attributes["比例穿透"] = 100
    target.attributes["防御"] = defense
    target.limits = engine._effective_limits
    result = engine._apply_damage(
        context, actor, target, 100, can_critical=False, can_block=False,
    )
    assert result.health_damage == pytest.approx(expected)


@pytest.mark.parametrize(("reduction", "expected"), [(70, 3), (69, 4), (-5, 11)])
def test_cooldown_rounds_real_fraction_only(services, reduction, expected):
    engine, _, actor, _ = _scene(services)
    actor.attributes["冷却缩减"] = reduction
    assert engine._skill_cooldown(actor, Skill("probe", "probe", cooldown_actions=10)) == expected


@pytest.mark.parametrize("reduction,expected", [(80, 20), (90, 20), (-50, 150)])
def test_percent_reduction_is_independent_multiplier(services, reduction, expected):
    engine, context, actor, target = _scene(services)
    target.attributes["伤害减免"] = reduction
    target.limits = engine._effective_limits
    assert target.value("伤害减免") == min(reduction, 80)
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


@pytest.mark.parametrize(("donor_spirit", "receiver_spirit", "require_full", "expected"), [
    (50, 1000, False, 0), (3, 990, False, 3), (3, 990, True, 0),
])
def test_transfer_respects_capacity_and_source_balance(
    services, donor_spirit, receiver_spirit, require_full, expected,
):
    engine, context, receiver, donor = _scene(services)
    donor.spirit, receiver.spirit = donor_spirit, receiver_spirit
    changed = engine._ability_transfer_resource(context, receiver, donor, {
        "来源目标": {"能力": "选择目标", "范围": "当前目标"},
        "接收目标": {"能力": "选择目标", "范围": "自身"},
        "来源资源": "精神",
        "接收资源": "精神",
        "数值": 10,
        "不足时是否失败": require_full,
    }, 1)

    assert changed is bool(expected)
    assert donor.spirit == donor_spirit - expected
    assert receiver.spirit == receiver_spirit + expected
    deltas = [e.amount for e in context.events if "转移资源" in e.tags]
    assert deltas == ([-expected, expected] if expected else [])
