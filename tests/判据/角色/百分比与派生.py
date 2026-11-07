"""判据 角色-146｜百分比与派生

域：角色 / 战斗
规则来源：基础属性百分比只乘等级成长；非基础属性直接相加；攻击/神识只派生
判什么：成长规则里力量的百分比基数是等级成长；战丹不直接给攻击/神识加属性。
不判什么：不判具体百分比数值与战丹强弱。
覆盖：data/角色/规则/成长/修士修炼.json、data/物品/内容/丹药/战丹/。
反例：战丹状态直接写攻击或神识属性。
"""
import json
from pathlib import Path

COVERS = (
    "data/角色/规则/成长/修士修炼.json",
    "data/物品/内容/丹药/战丹/",
)
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]


def test_base_attribute_percentage_uses_level_growth() -> None:
    rules = json.loads(
        (ROOT / "data/角色/规则/成长/修士修炼.json").read_text(encoding="utf-8")
    )
    bases = {
        str(row["名称"]): str(row["百分比基数"])
        for row in rules["基础属性"]
    }
    assert bases["力量"] == "等级成长"
    assert bases["气血上限"] == "等级成长"
    assert bases["神魂上限"] == "等级成长"
    assert bases["精神上限"] == "等级成长"
    assert bases["防御"] == "等级成长"
    assert bases["速度"] == "基础数值"


def test_war_pills_do_not_add_derived_attack_or_soul() -> None:
    hits = []
    for path in (ROOT / "data/物品/内容/丹药/战丹").glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))

        def walk(value) -> None:
            if isinstance(value, dict):
                attrs = value.get("属性")
                if isinstance(attrs, dict):
                    for key in ("攻击", "神识"):
                        if key in attrs:
                            hits.append((path.name, key))
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(payload)
    assert hits == []
