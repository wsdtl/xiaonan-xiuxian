"""判据 数据-112｜器阶归位

域：数据
规则来源：器阶是物品公共分类，炼器只持有材料参数
判什么：器阶身份在物品规则，器则只保留器阶材料；两张表逐项对应。
不判什么：不判炼器价格与强度。
覆盖：见 COVERS。
反例：器阶又塞回器则，或材料表与器阶表数量不一致。
"""
import json
from pathlib import Path

COVERS = ("data/物品/规则/器阶.json", "data/物品/规则/炼器/器则.json")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_stage_catalog_and_materials_are_separate() -> None:
    stage = json.loads((ROOT / "data/物品/规则/器阶.json").read_text(encoding="utf-8"))
    rows = stage["器阶"]
    assert [row["阶序"] for row in rows] == list(range(1, len(rows) + 1))
    for row in rows:
        assert set(row) == {"名称", "阶序", "开放器律孔", "等级范围"}
    weapon = json.loads(
        (ROOT / "data/物品/规则/炼器/器则.json").read_text(encoding="utf-8")
    )
    assert "器阶" not in weapon
    materials = weapon["器阶材料"]
    assert set(materials) == {row["名称"] for row in rows}
    for row in rows:
        material = materials[row["名称"]]
        assert set(material) == {"最低灵矿品级", "矿材份数"}
