"""判据 数据契约-012｜阵法材料显式

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：阵法基准当量与品级材料当量都写进数据。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：阵法材料显式规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_formation_material_fields_are_explicit() -> None:
    """阵法的基准当量和品级的材料当量都必须写进数据，不靠代码默认。"""

    formations = sorted((DATA_ROOT / "物品/内容/阵法").glob("*.json"))
    assert len(formations) == 54
    for path in formations:
        body = json.loads(path.read_text(encoding="utf-8"))
        assert body.get("基准当量") == 1000, path

    grades = json.loads((DATA_ROOT / "基础/定义/品级.json").read_text(encoding="utf-8"))
    assert [row["阵法材料当量"] for row in grades] == [1, 5, 25, 125, 625]
    assert all("灵石当量" not in row for row in grades)
