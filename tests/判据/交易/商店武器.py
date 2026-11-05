"""判据 交易-101｜商店武器

域：交易
规则来源：商店只卖本地特产与最低阶武器
判什么：所有商店货架非空，不出现气机/真意货架，武器只写 01 品级。
不判什么：不判价格。
覆盖：见 COVERS。
反例：商店重新上架气机/真意，或武器不是最低阶。
"""
import json
from pathlib import Path

COVERS = ("data/世界/内容/设施/", "game/core/trade/")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_shop_weapons_only_lowest() -> None:
    paths = sorted((ROOT / "data/世界/内容/设施").rglob("*商店.json"))
    assert paths
    for path in paths:
        value = json.loads(path.read_text(encoding="utf-8"))
        shelves = value.get("货架") or []
        assert shelves, path
        assert all(row.get("池名") not in {"气机", "真意"} for row in shelves), path
        assert any(
            str(row.get("池名") or "").startswith(("灵植-", "灵矿-"))
            for row in shelves
        ), path
        for row in shelves:
            if row.get("类别") == "武器":
                assert row.get("品级") == ["01"], path
