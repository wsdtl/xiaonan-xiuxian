"""判据 数据契约-004｜池索引分区

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：池索引每项都有文件标识与所属分区；池展开非空且成员不重复。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：池索引缺分区，或池展开出现重复成员。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_pool_index_has_declared_sections(data_service: JsonDataService) -> None:
    pools = data_service.pools()
    assert pools
    assert all(file_id and section for file_id, section in pools.items())


def test_pool_expansion_is_stable_and_deduplicated(
    data_service: JsonDataService,
) -> None:
    pools = data_service.pools()
    name = next(name for name in pools if name.startswith("灵植-"))
    members = data_service.pool_members((name,), pools[name])
    assert members
    assert len(members) == len(set(members))
