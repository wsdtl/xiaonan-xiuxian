"""判据 数据-110｜占位边界

域：数据
规则来源：已精修阿咸、丽雅、消炎、古月方、端木、休比、海问香、芙莉莲；其余 47 套构筑保留占位
判什么：八套真实构筑无占位标记，其余 47 套明确标记为占位。
不判什么：不判占位构筑的战斗强度。
覆盖：见 COVERS。
反例：占位构筑被当成正式内容，或真实构筑被误标占位。
"""

COVERS = ("data/战斗/内容/构筑/", "data/物品/内容/武器/")
ALWAYS = False


def test_placeholder_boundary(data_service) -> None:
    builds = data_service.entities("构筑")
    assert len(builds) == 55
    real = {"600001", "600002", "600003", "600004", "600005", "600006", "600007", "600008", "600009", "600010", "600011", "600012", "600013", "600014", "600015", "600016", "600017", "600018", "600019", "600020", "600021", "600022", "600023", "600024", "600025", "600026", "600027", "600028", "600029", "600030", "600031", "600032", "600033", "600034", "600035", "600036", "600037", "600038", "600039", "600040", "600041", "600042", "600043", "600044", "600045", "600046", "600047", "600048", "600049", "600050", "600051", "600052", "600053", "600054", "600055"}
    for content_id, build in builds.items():
        placeholder = content_id not in real
        if placeholder:
            assert build.get("占位") is True, content_id
        else:
            assert not build.get("占位"), content_id
        for category in ("功法", "真意"):
            ids = list(build[category])
            assert ids == sorted(ids), (content_id, category)
            for card_id in ids:
                card = data_service.entity(category, card_id)
                if placeholder:
                    assert str(card["名称"]).startswith("占位·"), (content_id, card_id)
                    if category == "真意":
                        assert card.get("占位") is True, card_id
                        assert not card.get("能力"), card_id
                else:
                    assert not str(card["名称"]).startswith("占位·"), (content_id, card_id)

    weapons = data_service.entities("武器")
    designed_weapons = {
        "710001", "710002", "710003", "710004", "710005", "710006",
        "710007", "710008", "710009", "710010", "710011", "710012", "710013", "710014", "710015", "710016", "710017", "710018", "710019", "710020", "710021", "710022", "710023", "710024", "710025", "710026", "710027", "710028", "710029", "710030", "710031", "710032", "710033", "710034", "710035", "710036", "710037", "710038", "710039", "710040", "710041", "710042", "710043", "710044", "710045", "710046", "710047", "710048", "710049", "710050", "710051", "710052", "710053", "710054", "710055",
    }
    for weapon_id, weapon in weapons.items():
        if weapon_id in designed_weapons:
            assert not weapon.get("占位"), weapon_id
            assert len(weapon["六项非基础"]) == 6, weapon_id
        else:
            assert weapon.get("占位") is True, weapon_id
            assert str(weapon["名称"]).startswith("占位·武器"), weapon_id
            assert not weapon.get("六项非基础"), weapon_id
