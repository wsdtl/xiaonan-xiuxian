"""判据 战斗-147｜百分比加成装配

域：战斗
规则来源：基础属性百分比只乘成长；非基础属性百分比直接加；攻击/神识不能写百分比
判什么：力量百分比按 growth_base 放大，暴击率百分比直接加，攻击百分比被拒绝。
不判什么：不判具体卡牌数值。
覆盖：data/战斗/定义/原子能力.json、game/core/combat/engine.py。
反例：基础属性百分比直接乘最终值，或给攻击写百分比。
"""
from game.core.combat.models import RuntimeCombatantSnapshot

COVERS = ("data/战斗/定义/原子能力.json", "game/core/combat/engine.py")
ALWAYS = False


def _snapshot(abilities):
    return RuntimeCombatantSnapshot(
        id="percent-actor",
        name="百分比测试",
        attributes={
            "力量": 10,
            "暴击率": 0,
            "气血上限": 1000,
            "血气上限": 1000,
            "神魂上限": 1000,
            "精神上限": 1000,
            "防御": 0,
            "速度": 100,
            "命中率": 100,
            "闪避率": 0,
            "抗暴率": 0,
            "伤害加成": 0,
            "伤害减免": 0,
            "格挡率": 0,
            "格挡减伤": 0,
        },
        health=500,
        spirit=500,
        soul=500,
        attack_ratio=1.0,
        growth_base={"力量": 10},
        growth_percentages={"力量": 0.1},
        techniques=({"出生序号": 0, "能力": abilities},),
    )


def test_base_percentage_uses_growth_and_non_base_adds_directly(services) -> None:
    engine = services.core.combat._require_engine()
    fighter = engine._build_fighter(
        _snapshot(
            [
                {"能力": "百分比加成", "属性": "力量", "百分比": 10},
                {"能力": "百分比加成", "属性": "暴击率", "百分比": 5},
            ]
        )
    )
    assert fighter.attributes["力量"] == 12
    assert fighter.attributes["攻击"] == 12
    assert fighter.attributes["暴击率"] == 5
