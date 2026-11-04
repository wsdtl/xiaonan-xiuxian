"""判据 数据契约-011B｜基础属性契约

域：数据契约
规则来源：修士修炼的基础属性全集与页面展示
判什么：六项基础属性齐全；五项每级固定成长；速度是另计机制；页面不得丢项或伪造速度每级值。
不判什么：不判具体数值平衡与战斗内速度上限。
覆盖：见 COVERS。
反例：把“等级成长.每级”误当成全部基础属性，导致速度被漏掉。
"""
import json
import pathlib

COVERS = (
    "data/角色/规则/成长/",
    "game/core/growth/",
    "static/character/",
    "tests/判据/清单.md",
)
ALWAYS = False
ROOT = pathlib.Path(__file__).resolve().parents[3]
RULE = ROOT / "data/角色/规则/成长/修士修炼.json"
DATA = ROOT / "static/character/data.js"
EXPECTED = ["血气上限", "神魂上限", "精神上限", "攻击", "防御", "速度"]


def _rule() -> dict:
    return json.loads(RULE.read_text(encoding="utf-8"))


def _page() -> dict:
    text = DATA.read_text(encoding="utf-8").strip()
    prefix = "window.CHARACTER_DATA = "
    assert text.startswith(prefix) and text.endswith(";")
    return json.loads(text[len(prefix):-1])


def test_base_attribute_contract_has_six_attributes() -> None:
    rule = _rule()
    growth = rule["基础属性"]
    assert [item["名称"] for item in growth] == EXPECTED
    assert [item["机制"] for item in growth] == ["每级"] * 5 + ["另计"]
    assert [item["百分比基数"] for item in growth] == ["等级成长"] * 5 + ["基础数值"]
    assert set(rule["等级成长"]["每级"]) == set(EXPECTED[:5])
    assert "速度" not in rule["等级成长"]["每级"]
    assert set(growth[-1]) == {"名称", "机制", "百分比基数"}


def test_base_attributes_are_numeric_not_percent_points() -> None:
    attributes = json.loads(
        (ROOT / "data/战斗/定义/属性.json").read_text(encoding="utf-8")
    )
    for name in EXPECTED:
        assert attributes[name]["口径"] == "数值", (
            f"基础属性 {name} 必须是数值口径，不能把百分比属性混进来"
        )
    for name, spec in attributes.items():
        if spec.get("口径") != "数值":
            assert name not in EXPECTED, f"百分比属性 {name} 不得写入基础属性"


def test_page_keeps_all_six_base_attributes() -> None:
    for variant in _page()["variants"]:
        growth = variant["growth"]
        assert [item["label"] for item in growth] == EXPECTED, variant["name"]
        speed = growth[-1]
        if variant["kind"] == "灵兽":
            assert isinstance(speed.get("value"), (int, float)), variant["name"]
        else:
            assert speed.get("value") is None, variant["name"]
            assert speed["note"] == "另计", variant["name"]


def test_criteria_list_count_is_current() -> None:
    files = [
        path
        for path in (ROOT / "tests/判据").rglob("*.py")
        if path.name != "__init__.py"
    ]
    text = (ROOT / "tests/判据/清单.md").read_text(encoding="utf-8")
    assert f"共 {len(files)} 个判据" in text, "清单.md 未刷新"


def test_legacy_growth_attribute_terms_are_gone() -> None:
    roots = (
        ROOT / "data/角色/说明.md",
        ROOT / "data/战斗/规则",
        ROOT / "static/character",
        ROOT / "文档/设计",
        ROOT / "文档/历史",
    )
    legacy = ("五项成长", "成长五属性", "成长属性", "属性成长", "不含速度", "五项基础属性")
    for root in roots:
        paths = [root] if root.is_file() else [
            path for path in root.rglob("*") if path.suffix in {".md", ".html", ".js", ".json"}
        ]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            for term in legacy:
                assert term not in text, f"{path} 仍在使用旧名：{term}"


def test_all_spirit_beasts_have_speed_growth() -> None:
    root = ROOT / "data/世界/内容/敌人"
    files = list(root.rglob("300*.json"))
    beasts = []
    for path in files:
        value = json.loads(path.read_text(encoding="utf-8"))
        if value.get("角色规则") == "灵兽":
            beasts.append((path, value))
    assert beasts
    for path, value in beasts:
        assert "速度" in (value.get("每级成长") or {}), path
