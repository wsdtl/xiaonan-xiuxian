"""判据 数据契约-001｜快照形状

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：快照装载后有文档、实体与池。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：快照形状规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_data_snapshot_has_expected_shape(data_service: JsonDataService) -> None:
    status = data_service.status()
    assert status.loaded
    assert status.document_count > 0
    assert status.entity_count > 0
    assert status.pool_count > 0
