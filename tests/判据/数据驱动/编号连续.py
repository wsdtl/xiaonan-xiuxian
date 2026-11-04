"""判据 数据驱动-014｜编号连续

域：数据驱动
规则来源：文档/架构/系统架构.md、文档/架构/微服务边界规范.md、data 组件说明与判据口径
判什么：每个两位前缀下的六位编号从 0001 连续排；编号实体的键唯一，抽查能按编号解析回原值。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：编号跳号、编号键重复，或编号解析不回来。
"""
from game.core.data import JsonDataService

from tests.支持.审查.数据驱动 import check_number_sequences

COVERS = (
    "data/",
    "game/core/data/",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def test_number_sequences() -> None:
    failures = check_number_sequences()
    assert not failures, _render_failures(failures)


def test_numbered_entities_are_unique_and_resolvable(
    data_service: JsonDataService,
) -> None:
    records = data_service.numbered_entities()
    keys = [(record.section, record.entity_id) for record in records]
    assert len(keys) == len(set(keys))
    for record in records[:25]:
        assert data_service.entity(record.section, record.entity_id) == record.value
