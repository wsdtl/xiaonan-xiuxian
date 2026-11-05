"""判据 数据-112｜器阶归位

域：数据
规则来源：器阶像品级一样是一张公共表单
判什么：器阶身份与矿材参数都在同一张表；器则不再重复器阶或旧辅材字段。
不判什么：不判炼器价格与强度。
覆盖：见 COVERS。
反例：器阶又拆成两份，或器则继续保留旧辅材。
"""
import json
from pathlib import Path

COVERS = ("data/玩法/炼制/炼器/规则/器阶.json", "data/玩法/炼制/炼器/规则/器则.json")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_stage_catalog_is_single_source() -> None:
    rows = json.loads(
        (ROOT / "data/玩法/炼制/炼器/规则/器阶.json").read_text(encoding="utf-8")
    )
    assert [row["阶序"] for row in rows] == list(range(1, len(rows) + 1))
    for row in rows:
        assert set(row) == {
            "名称",
            "阶序",
            "开放器律孔",
            "等级范围",
            "最低灵矿品级",
            "矿材份数",
        }
    weapon = json.loads(
        (ROOT / "data/玩法/炼制/炼器/规则/器则.json").read_text(encoding="utf-8")
    )
    assert "器阶" not in weapon
    assert "器阶材料" not in weapon
    assert "辅材" not in weapon
