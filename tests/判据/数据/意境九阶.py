"""判据 数据-104｜意境九阶

域：数据
规则来源：55 条武器专属九阶意境
判什么：55 条意境，全部有 1–9 阶与战斗档。
不判什么：不判九阶具体效果。
覆盖：见 COVERS。
反例：意境缺阶或不是九阶。
"""
COVERS = ("data/战斗/内容/意境/",)
ALWAYS = False

import json
from collections.abc import Mapping

from game.core.data import materialize


def _has_ability(value, name: str) -> bool:
    if isinstance(value, Mapping):
        if value.get("能力") == name:
            return True
        return any(_has_ability(child, name) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_has_ability(child, name) for child in value)
    return False


def test_yijing_nine_tiers(data_service) -> None:
    rows = data_service.entities("意境")
    assert len(rows) == 55
    assert len({value["名称"] for value in rows.values()}) == 55
    assert len(
        {
            json.dumps(materialize(value["质变"]), ensure_ascii=False, sort_keys=True)
            for value in rows.values()
        }
    ) == 55
    assert len(
        {
            json.dumps(materialize(value["质变监听"]), ensure_ascii=False, sort_keys=True)
            for value in rows.values()
        }
    ) == 55
    for content_id, value in rows.items():
        assert tuple(value.get("九阶")) == tuple(range(1, 10)), content_id
        assert isinstance(value.get("载体"), Mapping), content_id
        assert isinstance(value.get("战斗档"), Mapping), content_id
        assert set(value.get("质变") or {}) == {"7", "8", "9"}, content_id
    assert any(_has_ability(value, "追加攻击") for value in rows.values())
    assert any(_has_ability(value, "造成伤害") for value in rows.values())
