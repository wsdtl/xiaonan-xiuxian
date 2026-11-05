"""判据 战斗-102｜双伤害分资源

域：战斗
规则来源：真意伤害节点可写攻击系数/神识系数，物理打气血、神魂打神魂，共用防御
判什么：同一个节点同时带双系数时两段都落地；单系数时另一条命线不掉。
不判什么：不判具体技能威力与元素倍率。
覆盖：见 COVERS。
反例：只结算一段，或神魂伤害写进气血。
"""
import random

from game.core.combat.models import BattleContext, Fighter

COVERS = ("game/core/combat/",)
ALWAYS = False

ATTRIBUTES = {
    "力量": 100,
    "攻击": 100,
    "神识": 100,
    "防御": 0,
    "气血上限": 1000,
    "神魂上限": 1000,
    "精神上限": 1000,
    "暴击率": 0,
    "抗暴率": 0,
    "命中率": 100,
    "闪避率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def _context(engine):
    attacker = Fighter(
        id="a", name="攻", attributes=dict(ATTRIBUTES), health=1000, spirit=1000, soul=1000
    )
    target_attributes = {**ATTRIBUTES, "攻击": 0, "神识": 0, "命中率": 0}
    target = Fighter(
        id="b", name="靶", attributes=target_attributes, health=1000, spirit=1000, soul=1000
    )
    return BattleContext(random.Random(1), attacker, target, {}, engine=engine), attacker, target


def _hit(engine, coefficients: dict[str, float]) -> tuple[float, float]:
    context, attacker, target = _context(engine)
    effect = {
        **coefficients,
        "目标": {"能力": "选择目标", "范围": "敌方"},
        "能否暴击": False,
        "能否闪避": False,
        "能否格挡": False,
    }
    engine._ability_damage(context, attacker, target, effect, 1.0)
    return target.health, target.soul


def test_dual_damage_uses_two_resources(services) -> None:
    engine = services.core.combat._require_engine()
    health, soul = _hit(engine, {"攻击系数": 1, "神识系数": 1})
    assert health == 900
    assert soul == 900
    health, soul = _hit(engine, {"攻击系数": 1, "神识系数": 0})
    assert health == 900
    assert soul == 1000
    health, soul = _hit(engine, {"攻击系数": 0, "神识系数": 1})
    assert health == 1000
    assert soul == 900
