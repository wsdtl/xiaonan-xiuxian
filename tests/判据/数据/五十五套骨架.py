"""判据 数据-101｜五十五套骨架

域：数据
规则来源：数量契约：55 套 = 55 武器 = 11 个已设计种族 = 55 道侣，每把武器自带兵势，功法/真意各 330
判什么：四类内容数量正确，武器兵势齐全，类别符合声明。
不判什么：不判具体数值、名字与文案。
覆盖：见 COVERS。
反例：数量对不上，或旧类别又被加载。
"""
COVERS = ("data/", "game/core/pool/")
ALWAYS = False


def test_fifty_five_sets(data_service) -> None:
    assert len(data_service.entities("武器")) == 55
    assert len(data_service.entities("种族")) == 11
    assert len(data_service.entities("道侣")) == 55
    assert all(value.get("兵势") for value in data_service.entities("武器").values())
    assert len(data_service.entities("功法")) == 330
    assert len(data_service.entities("真意")) == 330
    assert len(data_service.entities("构筑")) == 55
