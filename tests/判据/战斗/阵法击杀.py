"""判据 战斗-171｜阵法击杀

域：战斗 / 阵法
规则来源：阵法冲击与普通伤害共用同一份死亡结算（文档/设计/战斗规则总纲.md 21）
判什么：冲击把修士打到神魂归零时，派发一次死亡后与击杀后，精神归零；阵基被冲垮不报死亡。
不判什么：不判冲击数值、检测倍率与轮转间隔。
覆盖：game/core/combat/engine.py、game/core/combat/formation_mechanism.py、data/物品/内容/阵法/
反例：阵法打死人不算死亡，死亡监听与击杀统计都收不到。
"""
import asyncio

from game.core.combat import CombatantSpec, CombatFormationSpec, CombatRequest, CombatReportSpec

COVERS = (
    "game/core/combat/engine.py",
    "game/core/combat/formation_mechanism.py",
    "data/物品/内容/阵法/",
)
ALWAYS = False
ATTR = {
    "力量": 10,
    "气血上限": 100000,
    "血气上限": 100000,
    "神魂上限": 100000,
    "精神上限": 1000,
    "防御": 10,
    "速度": 10,
    "命中率": 100,
    "闪避率": 0,
    "暴击率": 0,
    "抗暴率": 0,
    "伤害加成": 100,
    "伤害减免": 0,
    "格挡率": 0,
    "格挡减伤": 0,
}


def _actor(combatant_id: str, soul: float) -> CombatantSpec:
    return CombatantSpec(
        id=combatant_id,
        name=combatant_id,
        attributes=ATTR,
        level=10,
        health=100000,
        spirit=1000,
        soul=soul,
    )


def test_formation_kill_reports_death(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (_actor("左", 100000),),
                (_actor("右", 1),),
                seed=13,
                action_limit=40,
                report=CombatReportSpec(),
                left_formations=(
                    CombatFormationSpec("530010", "黄品", position=0, target_policy="前排"),
                ),
            )
        )
    )
    kinds = [event.kind for event in result.events]
    assert kinds.count("阵法冲击后") >= 1
    assert kinds.count("死亡后") == 1
    assert kinds.count("击杀后") == 1
    assert result.right.soul == 0.0
    assert result.right.spirit == 0.0
    _, view = services.core.combat.build_report_view(result.report)
    impact = next(e for e in view["animation"]["events"] if e["type"] == "formation_impact" and not e["hit_formation"])
    assert impact["soul_before"] == 1
    assert impact["soul_after"] == result.right.soul
    assert impact["after"] == result.right.health
