"""判据 数据-101｜五十五套骨架

域：数据
规则来源：重构基线 55 套 = 55 武器 = 55 种族 = 55 道侣 = 55 意境，功法/真意各 330
判什么：五类内容数量正确，气机类别已删除。
不判什么：不判具体数值、名字与文案。
覆盖：见 COVERS。
反例：数量对不上，或气机又被加载。
"""
import pytest

from game.core.data import JsonDataError

COVERS = ("data/", "game/core/pool/")
ALWAYS = False


def test_fifty_five_sets(data_service) -> None:
    assert len(data_service.entities("武器")) == 55
    assert len(data_service.entities("种族")) == 55
    assert len(data_service.entities("道侣")) == 55
    assert len(data_service.entities("意境")) == 55
    assert len(data_service.entities("功法")) == 330
    assert len(data_service.entities("真意")) == 330
    assert len(data_service.entities("构筑")) == 55
    with pytest.raises(JsonDataError):
        data_service.entities("气机")
