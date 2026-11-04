"""判据 数据契约-013｜四类构筑契约

域：数据契约
规则来源：game/core/data 的正式 JSON 契约与 data/ 的实际形状
判什么：功法、真意、气机、器律各按自身形状通过启动契约。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：四类构筑契约规则被违反，但当前检查未报错。
"""
from tests.支持.原测试.数据契约 import *

COVERS = (
    "data/",
    "game/core/data/",
    "game/core/combat/",
)
ALWAYS = False


def test_four_build_contracts_are_satisfied() -> None:
    """功法、真意、气机、器律各按自己的形状通过启动契约。"""

    from game.core.combat.builds import validate_builds
    from game.core.data import JsonDataService

    service = JsonDataService(DATA_ROOT)
    service.initialize(expand=expand_build_section)
    counts = validate_builds(service)
    assert set(counts) == {"功法", "真意", "气机", "器律"}
    assert all(value > 0 for value in counts.values())
