"""判据 战斗-157｜战斗装载

域：战斗 / 槽
规则来源：槽只保存来源引用，不保存最终属性
判什么：功法/真意/器律分别进槽，顺序稳定
不判什么：不判具体数值
覆盖：game/core/combat/loadout.py
反例：槽里出现算完的属性
"""
from game.core.combat.loadout import CombatLoadout, SlotRef

COVERS = ("game/core/combat/loadout.py",)
ALWAYS = False


def test_loadout_keeps_sources_only() -> None:
    loadout = CombatLoadout.from_equipped(
        weapon=SlotRef("武器", "710001"),
        equipped=(
            ("功法", "400101", 1, "黄品"),
            ("真意", "410101", 1, ""),
        ),
        laws=(("700001", 1, ""),),
        bloodline_dna="ABC",
    )
    assert loadout.techniques[0].content_id == "400101"
    assert loadout.intents[0].content_id == "410101"
    assert loadout.laws[0].content_id == "700001"
    assert [slot.kind for slot in loadout.slots()] == ["武器", "功法", "真意", "器律"]
