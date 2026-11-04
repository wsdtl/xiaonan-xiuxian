"""判据 数据契约-008｜材料显式

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：丹药与器律写显式材料，不回查炉法/难度/铸法/兽引。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：材料显式规则被违反，但当前检查未报错。
期：内容期临时；丹药/器律重构后重审。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_recipes_and_laws_use_explicit_materials(data_service: JsonDataService) -> None:
    """丹药与器律都写显式材料，不再回查炉法/难度/铸法/兽引。"""

    for medicine_id, value in data_service.entities("丹药").items():
        assert value.get("材料"), medicine_id
        assert "炉法" not in value and "炼制难度" not in value, medicine_id
    for law_id, value in data_service.entities("器律").items():
        assert value.get("材料"), law_id
        assert "铸法" not in value and "兽引" not in value, law_id
