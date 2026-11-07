"""判据 数据-121｜加成统一

域：数据 / 战斗
规则来源：基础属性只有固定值和百分比；非基础属性只有百分比；攻击/神识只派生
判什么：固定属性加成只出现在基础属性，百分比不加攻击/神识，卡面不出现“永久获得”。
不判什么：不判具体数值与器律强度。
覆盖：data/、game/core/combat/card_text.py。
反例：非基础属性写固定值，或攻击/神识写百分比。
"""
import json
from pathlib import Path

from game.core.combat.card_text import CardText

COVERS = ("data/", "game/core/combat/card_text.py")
ALWAYS = False
ROOT = Path(__file__).resolve().parents[3]
BASE = {"力量", "气血上限", "血气上限", "神魂上限", "精神上限", "防御", "速度"}


def test_only_base_attributes_get_fixed_bonuses() -> None:
    for path in (ROOT / "data").rglob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))

        def walk(value) -> None:
            if isinstance(value, dict):
                if value.get("能力") == "固定属性加成":
                    for key in dict(value.get("属性") or {}):
                        assert key in BASE, (path, key)
                if value.get("能力") == "百分比加成":
                    assert value.get("属性") not in {"攻击", "神识"}, path
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(payload)


def test_law_cards_do_not_use_old_bonus_wording(data_service) -> None:
    for content_id, entity in data_service.entities("器律").items():
        body = "\n".join(CardText(entity).body())
        assert "永久获得" not in body, content_id
        assert "常驻：" not in body, content_id
