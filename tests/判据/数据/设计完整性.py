"""判据 数据-110｜设计完整性

域：数据
规则来源：55 套道侣全部已设计，不再保留空壳构筑、空壳武器
判什么：55 套构筑都有 6 功法 + 6 真意；55 把武器都有六项非基础
不判什么：不判具体数值强度
覆盖：见 COVERS。
反例：某一套只有 5 张功法，或武器缺六项。
"""

COVERS = ("data/战斗/内容/构筑/", "data/物品/内容/武器/")
ALWAYS = False


def test_all_designs_are_complete(data_service) -> None:
    builds = data_service.entities("构筑")
    assert len(builds) == 55
    for content_id, build in builds.items():
        for category in ("功法", "真意"):
            ids = list(build[category])
            assert len(ids) == 6, (content_id, category, ids)
            assert ids == sorted(ids), (content_id, category)
            for card_id in ids:
                card = data_service.entity(category, card_id)
                assert str(card["名称"]).strip(), (content_id, card_id)
                assert card.get("能力"), (content_id, card_id)

    weapons = data_service.entities("武器")
    assert len(weapons) == 55
    for weapon_id, weapon in weapons.items():
        assert len(weapon["六项非基础"]) == 6, weapon_id
        assert str(weapon["名称"]).strip(), weapon_id
