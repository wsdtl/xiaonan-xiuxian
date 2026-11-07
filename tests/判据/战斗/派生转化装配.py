"""判据 战斗-143｜派生转化装配

域：战斗
规则来源：属性转化是装配期固定规则，来源属性按比例转成目标属性
判什么：防御100、力量10、攻魂0.6时，防御10%转攻击让攻击从6变16。
不判什么：不判事件触发、状态中途变化和有效上限。
覆盖：data/战斗/定义/原子能力.json、game/core/combat/engine.py。
反例：属性转化被当成监听效果，或来源被重复消费。
"""
from game.core.combat.models import RuntimeCombatantSnapshot

COVERS = (
    "data/战斗/定义/原子能力.json",
    "game/core/combat/engine.py",
)
ALWAYS = False


def _snapshot() -> RuntimeCombatantSnapshot:
    technique = {
        "出生序号": 0,
        "能力": [
            {
                "能力": "属性转化",
                "来源属性": "防御",
                "目标属性": "攻击",
                "转化比例": 0.1,
                "取整到": 0.1,
            },
            {
                "能力": "属性转化",
                "来源属性": "速度",
                "目标属性": "闪避率",
                "转化比例": 1.0,
                "取整到": 1.0,
            },
            {
                "能力": "固定增伤",
                "目标性别": "男",
                "倍率": 1.5,
            },
            {
                "能力": "固定破盾",
                "强度": 1,
            },
            {
                "能力": "固定目标优先",
                "排序": "血气比例从低到高",
            },
        ],
    }
    return RuntimeCombatantSnapshot(
        id="conversion-actor",
        name="转化者",
        attributes={
            "力量": 10,
            "防御": 100,
            "血气上限": 1000,
            "气血上限": 1000,
            "神魂上限": 1000,
            "精神上限": 1000,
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
        soul_ratio=0.0,
        techniques=(technique,),
    )


def test_attribute_conversion_is_assembled(services) -> None:
    engine = services.core.combat._require_engine()
    fighter = engine._build_fighter(_snapshot())
    assert fighter.attributes["攻击"] == 16
    assert fighter.attributes["闪避率"] == 80
    assert len(fighter.fixed_damage_rules) == 1
    assert fighter.fixed_damage_rules[0].multiplier == 1.5
    assert fighter.ignore_shield is True
    assert fighter.target_priority is not None
    assert fighter.target_priority.field == "血气比例"
