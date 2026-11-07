"""判据 战斗-142｜派生接管

域：战斗
规则来源：核心力量派生由统一管线计算，状态改力量后攻击/神识同步
判什么：带力量状态修正的参战者，攻击和神识按修正后的力量重算。
不判什么：不判次级转化与器律。
覆盖：game/core/combat/engine.py、game/core/combat/derivation.py。
反例：状态加了力量，攻击仍按旧力量算。
"""
import asyncio

from game.core.combat import CombatantSpec, CombatRequest, CombatStatusSpec

COVERS = ("game/core/combat/engine.py", "game/core/combat/derivation.py")
ALWAYS = False


def _actor() -> CombatantSpec:
    status = CombatStatusSpec(
        name="力量测试",
        category="增益",
        remaining_actions=1,
        duration_unit="状态承受者行动",
        modifiers=(("力量", 5),),
    )
    return CombatantSpec(
        id="derived-actor",
        name="派生者",
        attributes={
            "力量": 10,
            "血气上限": 1000,
            "气血上限": 1000,
            "神魂上限": 1000,
            "精神上限": 1000,
            "防御": 0,
            "速度": 100,
            "命中率": 100,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=500,
        spirit=500,
        soul=500,
        attack_ratio=0.6,
        soul_ratio=0.6,
        prepared_statuses=(status,),
    )


def _target() -> CombatantSpec:
    return CombatantSpec(
        id="derived-target",
        name="木桩",
        attributes={
            "力量": 1,
            "血气上限": 100000,
            "气血上限": 100000,
            "神魂上限": 100000,
            "精神上限": 100000,
            "防御": 0,
            "速度": 1,
            "命中率": 0,
            "闪避率": 0,
            "暴击率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=100000,
    )


def test_status_strength_updates_derived_attack(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest((_actor(),), (_target(),), seed=3, action_limit=1)
        )
    )
    assert result.left.attributes["攻击"] == 9
    assert result.left.attributes["神识"] == 9
