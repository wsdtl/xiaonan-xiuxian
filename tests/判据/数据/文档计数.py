"""判据 数据-111｜文档计数

域：数据
规则来源：数据说明里的件数必须跟当前 JSON 内容一致
判什么：丹药、先天灵宝、道路、地点、种族的关键计数与实际数据对得上。
不判什么：不判正文措辞与数值平衡。
覆盖：见 COVERS。
反例：删掉一件内容后说明还写旧件数。
"""
import ast
import json
import re
from collections import Counter
from pathlib import Path

COVERS = ("文档/设计/物品体系.md", "data/玩法/炼制/炼丹/规则/炼丹-说明.md", "data/玩法/修行/先天灵宝/说明.md", "data/世界/内容/道路/说明.md", "文档/设计/角色与成长.md")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_doc_counts_match_data(data_service) -> None:
    pills = len(data_service.entities("丹药"))
    item_doc = (ROOT / "文档/设计/物品体系.md").read_text(encoding="utf-8")
    assert f"{pills} 颗" in item_doc
    alchemy_doc = (ROOT / "data/玩法/炼制/炼丹/规则/炼丹-说明.md").read_text(encoding="utf-8")
    assert f"{pills} 颗" in alchemy_doc
    treasures = len(data_service.entities("先天灵宝"))
    treasure_doc = (ROOT / "data/玩法/修行/先天灵宝/说明.md").read_text(encoding="utf-8")
    assert f"当前 {treasures} 件" in treasure_doc
    roads = sum(
        len(json.loads(path.read_text(encoding="utf-8")))
        for path in (ROOT / "data/世界/内容/道路").glob("*.json")
    )
    locations = len(data_service.entities("地点"))
    road_doc = (ROOT / "data/世界/内容/道路/说明.md").read_text(encoding="utf-8")
    assert f"{roads}条道路" in road_doc
    assert f"{locations}个地点" in road_doc
    races = len(data_service.entities("种族"))
    role_doc = (ROOT / "文档/设计/角色与成长.md").read_text(encoding="utf-8")
    assert f"种族登记 {races} 条" in role_doc


def test_criterion_ids_are_unique() -> None:
    identifiers = []
    for path in (ROOT / "tests/判据").rglob("*.py"):
        document = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""
        first = document.splitlines()[0] if document else ""
        match = re.match(r"判据\s+([^｜]+)｜", first)
        if match:
            identifiers.append(match.group(1).strip())
    duplicates = [key for key, count in Counter(identifiers).items() if count > 1]
    assert not duplicates, duplicates
