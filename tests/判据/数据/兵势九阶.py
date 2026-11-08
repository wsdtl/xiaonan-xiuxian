"""判据 数据-104｜兵势九阶

域：数据
规则来源：兵势是武器自带数据，55 把武器各带九阶
判什么：每把武器都有兵势、九阶、载体、战斗档、7/8/9 质变，且兵势就是武器自身字段。
不判什么：不判具体平衡值。
覆盖：见 COVERS。
反例：兵势缺阶，或又拆回独立实体。
"""
from collections.abc import Mapping

COVERS = ("data/物品/内容/武器/",)
ALWAYS = False


def test_weapon_bingshi(data_service) -> None:
    weapons = data_service.entities("武器")
    assert len(weapons) == 55
    for content_id, value in weapons.items():
        body = value.get("兵势")
        assert isinstance(body, Mapping), content_id
        assert tuple(body.get("九阶") or ()) == tuple(range(1, 10)), content_id
        assert isinstance(body.get("载体"), Mapping), content_id
        counter = body.get("战斗档")
        assert isinstance(counter, Mapping), content_id
        assert str(counter.get("计量") or "") == "兵势档", content_id
        assert not {"定位", "主项轴", "倾向来源", "输出途径"} & set(body), content_id
        assert "兵势档·" not in repr(body), content_id
        assert set(body.get("质变") or {}) == {"7", "8", "9"}, content_id
        assert isinstance(body.get("质变监听"), Mapping), content_id


def test_designed_weapon_growth_is_not_copied(data_service) -> None:
    designed = {
        "710001",
        "710007",
        "710003",
        "710019",
        "710023",
        "710006",
        "710005",
        "710008",
    }
    signatures = set()
    for weapon_id in designed:
        weapon = data_service.entity("武器", weapon_id)
        growth = weapon["兵势"]["载体"]["增幅"]["每阶"]
        signatures.add(repr(sorted(growth.items())))
    assert len(signatures) == len(designed)
