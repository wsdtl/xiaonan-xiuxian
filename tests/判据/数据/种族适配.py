"""判据 数据-103｜种族适配

域：数据
规则来源：10 个已设计种族、寿元系数、稀疏武器适配
判什么：10 个已设计种族；适配可为空，非空时只写 0.6/1.2；每个种族保留寿元系数。
不判什么：不判适配分布是否平衡。
覆盖：见 COVERS。
反例：种族缺寿元，或适配写出 0.6/1.2 以外的显式值。
"""
from collections.abc import Mapping

COVERS = ("data/角色/内容/种族/",)
ALWAYS = False


def test_races(data_service) -> None:
    races = data_service.entities("种族")
    assert len(races) == 10
    for content_id, value in races.items():
        assert float(value.get("寿元系数") or 0) > 0, content_id
        assert "方向" not in str(value.get("说明") or ""), content_id
        affinity = value.get("武器适配") or {}
        assert isinstance(affinity, Mapping), content_id
        assert set(affinity.values()) <= {0.6, 1.2}, content_id
        for weapon_id in affinity:
            assert data_service.entity("武器", weapon_id), content_id
