"""判据 数据-001｜快照只读

域：数据
规则来源：game/core/data 的只读快照契约
判什么：数据服务返回的实体值不能原地修改，尝试写键必须抛 TypeError。
不判什么：不判数据内容、字段契约与装载性能。
覆盖：见 COVERS。
反例：向返回的实体字典写入新键成功。
"""
from __future__ import annotations

import pytest

from game.core.data import JsonDataService

COVERS = (
    "data/",
    "game/core/data/",
)
ALWAYS = False


def test_snapshot_is_read_only(data_service: JsonDataService) -> None:
    record = data_service.numbered_entities()[0]
    value = data_service.entity(record.section, record.entity_id)
    with pytest.raises(TypeError):
        value["__test_mutation__"] = True  # type: ignore[index]
