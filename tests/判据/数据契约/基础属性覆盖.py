"""判据 数据契约-012｜基础属性覆盖

域：数据契约
规则来源：基础属性即六项属性，属性覆盖给基础值，等级成长给增量方式
判什么：所有属性覆盖必须覆盖六项、顺序固定、值为数值；页面五个形态的基础属性也必须是六项。
不判什么：不判具体数值平衡。
覆盖：见 COVERS。
反例：只覆盖五項、神魂排在最后、速度缺失。
"""
import json
import pathlib

COVERS = (
    "data/角色/",
    "data/世界/内容/敌人/",
    "static/character/",
    "game/core/character/",
    "game/core/companion/",
    "game/core/enemy/",
)
ALWAYS = False
ROOT = pathlib.Path(__file__).resolve().parents[3]
EXPECTED = ["血气上限", "神魂上限", "精神上限", "攻击", "防御", "速度"]


def test_all_overrides_cover_six_in_canonical_order() -> None:
    checked = 0
    for path in (ROOT / "data").rglob("*.json"):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(value, dict) or "属性覆盖" not in value:
            continue
        overrides = value["属性覆盖"]
        assert list(overrides) == EXPECTED, f"{path} 属性覆盖顺序/缺项错误：{list(overrides)}"
        for key, item in overrides.items():
            assert isinstance(item, (int, float)) and not isinstance(item, bool), (
                f"{path} 属性覆盖.{key} 不是数值：{item}"
            )
        checked += 1
    assert checked >= 260


def test_page_variants_have_six_base_attributes() -> None:
    text = (ROOT / "static/character/data.js").read_text(encoding="utf-8").strip()
    prefix = "window.CHARACTER_DATA = "
    assert text.startswith(prefix) and text.endswith(";")
    data = json.loads(text[len(prefix):-1])
    for variant in data["variants"]:
        labels = [item["label"] for item in variant["stats"]]
        assert labels == EXPECTED, f"{variant['name']} 基础属性顺序/缺项错误：{labels}"
