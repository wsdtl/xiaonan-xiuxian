"""判据 数据-104｜兵势九阶

域：数据
规则来源：兵势是武器自带数据，55 把武器各带九阶
判什么：每把武器都有兵势计量、九阶上限、增幅表和原子能力数组，且不再有专用兵势字段。
不判什么：不判具体平衡值。
覆盖：见 COVERS。
反例：兵势缺阶，或又拆回独立实体。
"""
from collections.abc import Mapping, Sequence

COVERS = ("data/物品/内容/武器/",)
ALWAYS = False


def test_weapon_bingshi(data_service) -> None:
    weapons = data_service.entities("武器")
    assert len(weapons) == 55
    for content_id, value in weapons.items():
        body = value.get("兵势")
        assert isinstance(body, Mapping), content_id
        assert str(body.get("计量") or "") == "兵势档", content_id
        assert int(body.get("上限") or 0) == 9, content_id
        amp = body.get("增幅")
        assert isinstance(amp, Mapping), content_id
        assert isinstance(amp.get("基准"), Mapping), content_id
        assert isinstance(amp.get("每阶"), Mapping), content_id
        abilities = body.get("能力")
        assert isinstance(abilities, Sequence) and not isinstance(
            abilities, (str, bytes)
        ), content_id
        assert not {"九阶", "载体", "战斗档", "质变", "质变监听", "戒律"} & set(body), content_id
        assert "兵势档·" not in repr(body), content_id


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
        growth = weapon["兵势"]["增幅"]["每阶"]
        signatures.add(repr(sorted(growth.items())))
    assert len(signatures) == len(designed)
