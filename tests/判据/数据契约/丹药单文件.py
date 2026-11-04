"""判据 数据契约-010｜丹药单文件

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：四类丹药一个文件一颗，文件根是单个对象。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：丹药单文件规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_pills_are_flat_one_entity_per_file() -> None:
    """四类丹药都像战丹一样铺开：一个文件一颗，文件根是单个对象。"""

    for kind in ("恢复丹", "战丹", "突破丹", "特殊丹"):
        files = sorted((DATA_ROOT / "物品/内容/丹药" / kind).rglob("*.json"))
        assert files, kind
        for path in files:
            row = json.loads(path.read_text(encoding="utf-8"))
            assert isinstance(row, dict), path
            assert path.stem == f"{row['编号']}-{row['名称']}", path
