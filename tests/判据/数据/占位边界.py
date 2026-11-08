"""判据 数据-110｜占位边界

域：数据
规则来源：已精修阿咸、丽雅、消炎、古月方、端木、休比、海问香、芙莉莲；其余 47 套构筑保留占位
判什么：八套真实构筑无占位标记，其余 47 套明确标记为占位。
不判什么：不判占位构筑的战斗强度。
覆盖：见 COVERS。
反例：占位构筑被当成正式内容，或真实构筑被误标占位。
"""

COVERS = ("data/战斗/内容/构筑/",)
ALWAYS = False


def test_placeholder_boundary(data_service) -> None:
    builds = data_service.entities("构筑")
    assert len(builds) == 55
    real = {"600001", "600002", "600003", "600004", "600005", "600006", "600007", "600008"}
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
                else:
                    assert not str(card["名称"]).startswith("占位·"), (content_id, card_id)
