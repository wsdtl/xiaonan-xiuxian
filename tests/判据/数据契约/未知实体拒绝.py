"""判据 数据契约-005｜未知实体拒绝

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：按不存在的类别/编号查询必须被拒绝。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：未知实体拒绝规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_unknown_entity_is_rejected(data_service: JsonDataService) -> None:
    with pytest.raises(JsonDataError):
        data_service.entity("不存在的类别", "000000")
