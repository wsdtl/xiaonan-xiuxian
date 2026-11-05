"""判据 数据-113｜丹药材料单

域：数据
规则来源：丹药只有一张材料清单，不再有药引与辅材字段
判什么：丹则没有药引，丹药实体没有再出现药引/辅材键。
不判什么：不判材料数值与成丹强度。
覆盖：见 COVERS。
反例：丹药又拆回药引+辅材两套。
"""
import json
from pathlib import Path

COVERS = ("data/玩法/炼制/炼丹/规则/", "data/物品/内容/丹药/", "data/物品/展示/文本.json")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _walk_keys(value):
    if isinstance(value, dict):
        yield from value.keys()
        for child in value.values():
            yield from _walk_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_keys(child)


def test_pills_only_have_one_material_list() -> None:
    rule = json.loads(
        (ROOT / "data/玩法/炼制/炼丹/规则/丹则.json").read_text(encoding="utf-8")
    )
    assert "药引" not in rule
    for path in (ROOT / "data/物品/内容/丹药").rglob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        keys = set(_walk_keys(data))
        assert "药引" not in keys, path
        assert "辅材" not in keys, path
    copy = json.loads(
        (ROOT / "data/物品/展示/文本.json").read_text(encoding="utf-8")
    )
    preview = copy["预览"]
    assert "药引" not in preview
    assert "辅材" not in preview
