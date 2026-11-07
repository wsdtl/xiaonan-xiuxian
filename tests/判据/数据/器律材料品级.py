"""判据 数据-122｜器律材料品级

域：数据
规则来源：器律的全部材料按器阶取最低品级
判什么：灵器黄品、法器玄品、法宝地品、后天灵宝天品。
不判什么：不判材料数量。
覆盖：data/物品/内容/器律/。
反例：所有器阶的材料都写黄品。
"""
import json
from pathlib import Path

COVERS = ("data/物品/内容/器律/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
GRADES = {"灵器": "黄品", "法器": "玄品", "法宝": "地品", "后天灵宝": "天品"}


def test_law_beast_material_grade_follows_stage() -> None:
    paths = sorted((ROOT / "data/物品/内容/器律").rglob("*.json"))
    assert len(paths) == 64
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["材料"], path
        assert all(
            material.get("最低品级") == GRADES[data["器阶"]]
            for material in data["材料"]
        ), path
