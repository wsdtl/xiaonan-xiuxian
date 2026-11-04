"""判据 战斗-003｜回合定义

域：战斗
规则来源：data/战斗/说明.md 的回合口径
判什么：一次主行动就是一个回合。
不判什么：不判触发预算字段、具体数值与卡面强度。
覆盖：见 COVERS。
反例：说明里重新出现“引擎没有回合”或“全体行动完才是一回合”。
"""
from pathlib import Path

COVERS = ("data/战斗/说明.md",)
ALWAYS = False

DATA = Path(__file__).resolve().parents[3] / "data"


def test_turn_definition() -> None:
    docs = (DATA / "战斗/说明.md").read_text(encoding="utf-8")
    assert "一次主行动就是一个回合" in docs
    assert "引擎没有“回合”" not in docs
