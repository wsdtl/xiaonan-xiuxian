"""判据 数据-132｜功法类型显式

域：数据
规则来源：功法类型只有主动/应对；轮询是执行方式，不是类型值
判什么：330 个功法全部带功法类型，且只有主动/应对。
不判什么：不判具体技能效果与冷却数值。
覆盖：data/战斗/内容/功法/。
反例：功法靠缺省“主动”混过去，或把执行方式“轮询”写进类型。
"""
import json
from pathlib import Path

COVERS = ("data/战斗/内容/功法/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_gongfa_type_is_explicit() -> None:
    paths = sorted((ROOT / "data/战斗/内容/功法").rglob("*.json"))
    assert len(paths) == 330
    rows = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
    assert {str(row.get("功法类型")) for row in rows} == {"主动", "应对"}
    assert all(str(row.get("功法类型")) != "轮询" for row in rows)
    contract = json.loads(
        (ROOT / "data/战斗/规则/构筑契约.json").read_text(encoding="utf-8")
    )
    assert contract["功法"]["功法类型选项"] == ["主动", "应对"]
    assert sum(row.get("功法类型") == "应对" for row in rows) == 111
