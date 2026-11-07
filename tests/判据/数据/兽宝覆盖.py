"""判据 数据-115｜兽宝覆盖

域：数据
规则来源：64 兽宝 × 64 战丹 × 64 器律，设计归纳不落成身份字段
判什么：兽宝、战丹、器律各 64；战丹与器律各恰好覆盖每颗兽宝一次；兽宝不留身份字段。
不判什么：不判战丹效果与器律器阶。
覆盖：data/物品/内容/兽宝/、data/物品/内容/丹药/战丹/、data/物品/内容/器律/。
反例：某颗兽宝没有战丹或器律引用，或数据里出现“战丹身份”。
"""
import json
from collections import Counter
from pathlib import Path

COVERS = (
    "data/物品/内容/兽宝/",
    "data/物品/内容/丹药/战丹/",
    "data/物品/内容/器律/",
)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def _beasts() -> dict[str, Path]:
    return {
        str(json.loads(path.read_text(encoding="utf-8")).get("编号")): path
        for path in (ROOT / "data/物品/内容/兽宝").rglob("*.json")
    }


def test_exactly_64_beasts() -> None:
    assert len(_beasts()) == 64


def test_war_pills_cover_each_beast_once() -> None:
    covered: Counter[str] = Counter()
    paths = sorted((ROOT / "data/物品/内容/丹药/战丹").glob("*.json"))
    assert len(paths) == 64
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        ids = [
            str(value.get("编号"))
            for value in data.get("材料", [])
            if value.get("类别") == "兽宝"
        ]
        assert len(ids) == 1, path
        covered[ids[0]] += 1
    assert set(covered) == set(_beasts())
    assert set(covered.values()) == {1}


def test_laws_cover_each_beast_once() -> None:
    covered: Counter[str] = Counter()
    paths = sorted((ROOT / "data/物品/内容/器律").rglob("*.json"))
    assert len(paths) == 64
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        ids = [
            str(value.get("编号"))
            for value in data.get("材料", [])
            if value.get("类别") == "兽宝"
        ]
        assert len(ids) == 1, path
        covered[ids[0]] += 1
    assert set(covered) == set(_beasts())
    assert set(covered.values()) == {1}


def test_beasts_do_not_store_identity_fields() -> None:
    forbidden = {"战丹身份", "器律身份", "对应战丹", "对应器律"}
    for path in _beasts().values():
        data = json.loads(path.read_text(encoding="utf-8"))
        assert not forbidden & set(data), path
