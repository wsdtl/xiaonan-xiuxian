"""判据 数据-124｜丹药边界

域：数据
规则来源：丹药只作用于基础属性；非基础属性只按百分比描述，攻击/神识只由力量派生
判什么：184 颗丹药的状态属性和永久属性不出现攻击/神识，永久属性只出现基础属性。
不判什么：不判具体数值与品级。
覆盖：data/物品/内容/丹药/。
反例：突破丹写攻击，或战丹状态写暴击率固定值。
"""
import json
from pathlib import Path

COVERS = ("data/物品/内容/丹药/",)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
BASE = {"力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御", "速度"}


def test_pills_do_not_add_derived_or_non_base_attributes() -> None:
    paths = sorted((ROOT / "data/物品/内容/丹药").rglob("*.json"))
    assert len(paths) == 184
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))

        def walk(value) -> None:
            if isinstance(value, dict):
                attrs = value.get("属性")
                if isinstance(attrs, dict):
                    for key in attrs:
                        assert key in BASE, (path, key)
                if isinstance(value.get("永久属性"), dict):
                    for key in value["永久属性"]:
                        assert key in BASE, (path, key)
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(data)
