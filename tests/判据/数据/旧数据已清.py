"""判据 数据-105｜旧数据已清

域：数据
规则来源：删除气机/旧功法/旧真意/旧意境/旧种族
判什么：旧目录不存在，编号定义里没有 42 气机。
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
    for relative in (
        "data/战斗/内容/气机",
    ):
        assert not (ROOT / relative).exists(), relative
    numbering = json.loads((ROOT / "data/基础/定义/编号.json").read_text(encoding="utf-8"))
    assert all(row.get("类别") != "气机" for row in numbering["编号前缀"])
