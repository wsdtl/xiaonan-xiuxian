"""判据 探险-101｜武器掉落

域：探险
规则来源：敌方修士掉构筑武器，实例在探险结算时生成
判什么：战胜敌人后武器掉落进入某个存活者，不被当成普通物品堆叠。
不判什么：不判掉率与器阶分布。
覆盖：见 COVERS。
反例：武器掉落被忽略，只掉兽宝/丹药。
"""
from game.core.combat.contracts import CombatantSpec
from game.core.enemy.contracts import EnemyDrop, EnemyInstance, EnemyReward
from game.core.exploration.service import _allocate_rewards

COVERS = ("game/core/exploration/", "game/core/character/")
ALWAYS = False


def test_enemy_weapon_enters_loot() -> None:
    enemy = EnemyInstance(
        "测试敌人",
        CombatantSpec(id="e1", name="测试敌人", attributes={}),
        EnemyReward(
            spirit_stones=10,
            weapon_experience=0,
            drops=(),
            weapon_drops=(EnemyDrop("", "", 1, "710002", "凡器", 1),),
        ),
    )
    allocation = _allocate_rewards((enemy,), {"u1"})
    assert allocation["u1"]["武器"] == [
        {"编号": "710002", "器阶": "凡器", "等级": 1}
    ]
    assert allocation["u1"]["掉落"] == {}
