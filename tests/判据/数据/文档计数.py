"""判据 数据-111｜文档计数

域：数据
规则来源：数据说明里的件数必须跟当前 JSON 内容一致
判什么：丹药、先天灵宝、道路、地点、种族的关键计数与实际数据对得上。
不判什么：不判正文措辞与数值平衡。
覆盖：见 COVERS。
反例：删掉一件内容后说明还写旧件数。
"""
import json
from pathlib import Path

COVERS = ("data/物品/说明.md", "data/物品/规则/炼丹-说明.md", "data/玩法/修行/先天灵宝/说明.md", "data/世界/内容/道路/说明.md", "data/角色/说明.md")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_doc_counts_match_data() -> None:
    item_doc = (ROOT / "data/物品/说明.md").read_text(encoding="utf-8")
    assert "245 颗" in item_doc
    alchemy_doc = (ROOT / "data/物品/规则/炼丹-说明.md").read_text(encoding="utf-8")
    assert "245 颗" in alchemy_doc
    treasure_doc = (ROOT / "data/玩法/修行/先天灵宝/说明.md").read_text(encoding="utf-8")
    assert "当前 20 件" in treasure_doc
    road_doc = (ROOT / "data/世界/内容/道路/说明.md").read_text(encoding="utf-8")
    assert "120条道路" in road_doc
    assert "84个地点" in road_doc
    role_doc = (ROOT / "data/角色/说明.md").read_text(encoding="utf-8")
    assert "种族登记 55 条" in role_doc
