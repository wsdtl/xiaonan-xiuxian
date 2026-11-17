"""判据 数据-105｜内容编号范围

域：数据
规则来源：内容层编号前缀符合登记范围
判什么：42 与 63 不在编号声明中，战斗内容目录不使用 63 前缀。
不判什么：不判战斗数值。
覆盖：见 COVERS。
反例：未登记的 42 或 63 前缀出现在内容层。
"""
import json
from pathlib import Path

COVERS = ("data/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_content_prefix_range() -> None:
    numbering = json.loads((ROOT / "data/基础/定义/编号.json").read_text(encoding="utf-8"))
    assert all(row.get("前缀") != "42" for row in numbering["编号前缀"])
    assert all(row.get("前缀") != "63" for row in numbering["编号前缀"])
    assert not any(
        path.name.startswith("63")
        for path in (ROOT / "data/战斗/内容").iterdir()
    )
