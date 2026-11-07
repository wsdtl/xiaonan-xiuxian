"""判据 数据-123｜突破丹边界

域：数据
规则来源：突破丹只给境界突破和一项永久基础属性；攻击/神识只由力量派生
判什么：108 颗突破丹类型正确、永久属性只有一项基础属性、无攻击/神识、无血气上限别名。
不判什么：不判具体数值与目标境界是否平衡。
覆盖：data/物品/内容/丹药/突破丹/。
反例：突破丹永久属性写攻击，或写血气上限导致人物面板不增长。
"""
import json
from pathlib import Path

COVERS = ("data/物品/内容/丹药/突破丹/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
BASE = {"力量", "气血上限", "神魂上限", "精神上限", "防御", "速度"}


def test_breakthrough_pills_use_base_attributes_only() -> None:
    paths = sorted((ROOT / "data/物品/内容/丹药/突破丹").glob("*.json"))
    assert len(paths) == 108
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        effect = data["使用效果"]
        assert effect["类型"] == "境界突破", path
        permanent = effect["永久属性"]
        assert len(permanent) == 1, path
        key = next(iter(permanent))
        assert key in BASE, (path, key)
        assert key not in {"攻击", "神识", "血气上限"}, (path, key)
