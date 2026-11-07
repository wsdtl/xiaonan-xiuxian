"""判据 角色-118｜战外服丹加成

域：角色
规则来源：战外服丹吃常驻“治疗加成 × 受疗加成”
判什么：两个加成按百分比相乘，缺省各 100%。
不判什么：不判人物/道侣完整服丹事务。
覆盖：game/core/character/service.py、game/core/companion/service.py。
反例：战外服丹只按基础百分比，不吃常驻加成。
"""
from game.core.character.service import _treatment_multiplier as character_multiplier
from game.core.companion.service import _treatment_multiplier as companion_multiplier

COVERS = ("game/core/character/service.py", "game/core/companion/service.py")
ALWAYS = False


def test_out_of_battle_recovery_multiplier() -> None:
    assert character_multiplier({}) == 1.0
    assert character_multiplier({"治疗加成": 200, "受疗加成": 100}) == 2.0
    assert character_multiplier({"治疗加成": 200, "受疗加成": 150}) == 3.0
    assert character_multiplier({"治疗加成": 0, "受疗加成": 100}) == 0.0
    assert companion_multiplier({"治疗加成": 200, "受疗加成": 100}) == 2.0
