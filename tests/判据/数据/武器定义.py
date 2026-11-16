"""判据 数据-102｜武器定义

域：数据
规则来源：55 武器定义与赤手空拳基线
判什么：每把武器有攻魂系数、六项非基础、兵势计量与原子能力数组；赤手空拳是 5:5。
不判什么：不判具体平衡值。
覆盖：见 COVERS。
反例：武器缺攻魂系数或兵势。
"""
COVERS = ("data/物品/内容/武器/", "game/core/item_catalog/")
ALWAYS = False

from collections.abc import Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_weapon_definitions(data_service) -> None:
    weapons = data_service.entities("武器")
    assert len(weapons) == 55
    designed = {
        "710001", "710002", "710003", "710004", "710005", "710006",
        "710007", "710008", "710009", "710010", "710011", "710012", "710013", "710014", "710015", "710016", "710017", "710018", "710019", "710020", "710021", "710022", "710023", "710024", "710025", "710026", "710027", "710028", "710029", "710030", "710031", "710032", "710033", "710034", "710035", "710036", "710037", "710038", "710039", "710040", "710041", "710042", "710043", "710044", "710045", "710046", "710047", "710048", "710049", "710050", "710051", "710052", "710053", "710054", "710055",
    }
    for content_id, value in weapons.items():
        if value.get("占位"):
            assert content_id not in designed, content_id
            assert str(value["名称"]).startswith("占位·武器"), content_id
            assert not value.get("六项非基础"), content_id
            assert isinstance(value.get("兵势"), Mapping), content_id
            continue
        coefficients = value.get("攻魂系数")
        assert isinstance(coefficients, Mapping), content_id
        assert set(coefficients) == {"攻击", "神识"}, content_id
        stats = set(value.get("六项非基础") or {})
        assert len(stats) == 6, (content_id, stats)
        assert isinstance(value.get("兵势"), Mapping), content_id
        body = value["兵势"]
        assert str(body.get("计量") or "") == "兵势档", content_id
        assert int(body.get("上限") or 0) == 9, content_id
        abilities = body.get("能力")
        assert isinstance(abilities, Sequence) and not isinstance(
            abilities, (str, bytes)
        ), content_id
        assert "占位" not in str(value.get("说明") or ""), content_id
        assert "方向" not in str(value.get("说明") or ""), content_id
        assert (ROOT / value["图片"]).is_file(), content_id
    bare = weapons["710001"]
    assert bare["名称"] == "赤手空拳"
    assert bare["攻魂系数"] == {"攻击": 0.5, "神识": 0.5}


def test_designed_weapons_have_six_stats(data_service) -> None:
    """六项按角色定位挑；不要求不同武器的六项类别互不相同。"""

    designed = {
        "710001",
        "710002",
        "710003",
        "710004",
        "710005",
        "710006",
        "710007",
        "710008",
        "710009",
        "710010",
        "710011",
        "710012",
        "710013",
        "710014",
        "710015",
        "710016",
        "710017",
        "710018",
        "710019",
        "710020",
        "710021",
        "710022",
        "710023",
        "710024",
        "710025",
        "710026",
        "710027",
        "710028",
        "710029",
        "710030",
        "710031",
        "710032",
        "710033",
        "710034",
        "710035",
        "710036",
        "710037",
        "710038",
        "710039",
        "710040",
        "710041",
        "710042",
        "710043",
        "710044",
        "710045",
        "710046",
        "710047",
        "710048",
        "710049",
        "710050",
        "710051",
        "710052",
        "710053",
        "710054",
        "710055",
    }
    for weapon_id in designed:
        stats = data_service.entity("武器", weapon_id)["六项非基础"]
        assert len(stats) == 6, (weapon_id, stats)

