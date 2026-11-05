"""判据 数据-109｜构筑完整

域：数据
规则来源：55 套构筑各 6 功法 + 6 真意，并绑定同一方向武器
判什么：每套构筑的武器、功法、真意都存在且属于同一方向。
不判什么：不判构筑强度与战斗表现。
覆盖：见 COVERS。
反例：构筑引用已删除卡，或卡的方向与武器不一致。
"""

COVERS = ("data/战斗/内容/构筑/",)
ALWAYS = False


def test_builds_reference_same_direction(data_service) -> None:
    builds = data_service.entities("构筑")
    assert len(builds) == 55
    for content_id, build in builds.items():
        weapon_id = str(build["武器"])
        weapon = data_service.entity("武器", weapon_id)
        assert weapon["编号"] == weapon_id
        race_id = str(build["建议种族"])
        assert race_id in data_service.entities("种族"), (content_id, race_id)
        for category in ("功法", "真意"):
            ids = tuple(build[category])
            assert len(ids) == 6, content_id
            for card_id in ids:
                card = data_service.entity(category, card_id)
                assert str(card["方向"]) == weapon_id, (content_id, card_id)
