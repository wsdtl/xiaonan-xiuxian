"""判据 数据契约-006｜旧名已清

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：数据里不再出现兼容名与归脉旧词。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：旧名已清规则被违反，但当前检查未报错。
期：内容期临时；旧词清零后重审是否保留。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_obsolete_names_are_absent() -> None:
    json_files = DATA_ROOT.rglob("*.json")
    assert all("兼容名" not in path.read_text(encoding="utf-8") for path in json_files)
    assert all("归脉" not in path.read_text(encoding="utf-8") for path in json_files)
