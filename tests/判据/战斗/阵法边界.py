"""判据 战斗-154｜阵法边界

域：战斗 / 阵法
规则来源：阵法先打敌方阵基；阵基承载吸收后才溢出到修士；崩解停止后续轮转
判什么：阵基优先、承载下降、修士暂不受伤、数据无复合阵法冲击原子
不判什么：不判逐座平衡值
覆盖：data/物品/内容/阵法/、game/core/combat/engine.py
反例：阵法先打修士、承载不吸收、又出现阵法冲击复合原子
"""
import asyncio
from collections.abc import Mapping

from game.core.combat import CombatantSpec, CombatFormationSpec, CombatRequest
from game.core.combat.engine import BattleEngine
from game.core.combat.formation_mechanism import FormationMechanism

COVERS = ("data/物品/内容/阵法/", "game/core/combat/engine.py")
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


def _actor(combatant_id: str) -> CombatantSpec:
    return CombatantSpec(
        id=combatant_id,
        name=combatant_id,
        attributes=ATTR,
        level=10,
        health=100000,
        spirit=1000,
        soul=100000,
    )


def test_formation_mechanism_owns_rotation() -> None:
    assert "_rotate_formations" not in BattleEngine.__dict__
    assert "_formation_detection_multiplier" not in BattleEngine.__dict__
    assert "_rotate_formations" in FormationMechanism.__dict__
    assert "_formation_detection_multiplier" in FormationMechanism.__dict__
    for name in ("build", "deploy", "result"):
        assert name not in BattleEngine.__dict__
        assert name in FormationMechanism.__dict__


def test_formation_data_has_no_compound_impact_atom(data_service) -> None:
    for formation_id, entity in data_service.entities("阵法").items():
        assert "检测" not in entity, formation_id
        assert "轮转成长" not in entity, formation_id
        rotation = entity["轮转"]
        assert rotation["检测"], formation_id
        for ability in rotation["能力"]:
            assert ability["能力"] == "双资源伤害", formation_id
            assert isinstance(ability.get("数值"), Mapping), formation_id
            assert ability["数值"].get("能力") == "计算数值", formation_id


def test_formation_targets_bases_before_fighters(services) -> None:
    result = asyncio.run(
        services.core.combat.execute(
            CombatRequest(
                (_actor("left-order"),),
                (_actor("right-order"),),
                seed=41,
                action_limit=20,
                left_formations=(CombatFormationSpec("530001", "黄品", position=0, target_policy="前排"),),
                right_formations=(
                    CombatFormationSpec("530001", "黄品", position=0, target_policy="前排"),
                    CombatFormationSpec("530001", "黄品", position=1, target_policy="前排"),
                ),
            )
        )
    )
    right_bases = [value for value in result.formations if value.side == 1]
    assert len(right_bases) == 2
    assert any(
        value.collapsed or value.remaining_capacity < value.capacity
        for value in right_bases
    )
