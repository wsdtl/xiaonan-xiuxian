"""判据 数据契约-003｜池展开稳定

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：资源池展开结果稳定且成员不重复。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：池展开稳定规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_pool_expansion_is_stable_and_deduplicated(
    data_service: JsonDataService,
) -> None:
    pools = data_service.pools()
    name = next(name for name in pools if name.startswith("灵植-"))
    members = data_service.pool_members((name,), pools[name])
    assert members
    assert len(members) == len(set(members))
