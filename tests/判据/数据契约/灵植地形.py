"""判据 数据契约-007｜灵植地形

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：灵植是纯材料，地形只体现在目录与池名。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：灵植地形规则被违反，但当前检查未报错。
期：内容期临时；材料内容重构后重审。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_herbs_use_their_directory_terrain(data_service: JsonDataService) -> None:
    """灵植和灵矿/兽宝一样是纯材料，地形只在目录/池名上。"""

    herbs = [
        item_id
        for item_id in data_service.entities("基础物品")
        if data_service.entity_record("基础物品", item_id).number_category == "灵植"
    ]
    assert herbs
    for item_id in herbs:
        value = data_service.entity("基础物品", item_id)
        assert "地形" not in value, item_id
        assert "本脉" not in value, item_id
