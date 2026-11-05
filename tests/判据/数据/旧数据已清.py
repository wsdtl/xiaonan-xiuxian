"""判据 数据-105｜旧数据已清

域：数据
规则来源：旧内容层与旧编号前缀已删除
判什么：旧编号前缀与旧内容目录不存在。
不判什么：不判旧 git 历史。
覆盖：见 COVERS。
反例：旧目录或 42 前缀回流。
"""
import json
from pathlib import Path

COVERS = ("data/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_old_data_removed() -> None:
    numbering = json.loads((ROOT / "data/基础/定义/编号.json").read_text(encoding="utf-8"))
    assert all(row.get("前缀") != "42" for row in numbering["编号前缀"])
    assert all(row.get("前缀") != "63" for row in numbering["编号前缀"])
    assert not any(
        path.name.startswith("63")
        for path in (ROOT / "data/战斗/内容").iterdir()
    )
