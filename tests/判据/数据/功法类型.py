"""判据 数据-117｜功法类型显式

域：数据
规则来源：功法必须显式声明轮询或应对，不再靠缺省值
判什么：330 个功法全部带功法类型，且只有轮询/应对。
不判什么：不判具体技能效果与冷却数值。
覆盖：data/战斗/内容/功法/。
反例：功法靠缺省“轮询”混过去。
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
    assert {str(row.get("功法类型")) for row in rows} == {"轮询", "应对"}
    assert sum(row.get("功法类型") == "应对" for row in rows) == 24
