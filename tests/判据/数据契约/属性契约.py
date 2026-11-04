"""判据 数据契约-014｜属性契约

域：数据契约
规则来源：data/基础 的属性定义、属性块与长期伤势
判什么：基础属性血气/神魂必须成对同值；发展效果允许单轴，双写必须同值；长期伤势每一条血量伤害必须有神魂伤害同构。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：血气/神魂不成对，或伤势只写血气伤害不写神魂同构。
"""
from tests.支持.审查.数据驱动 import (
    check_injury_soul_damage,
    check_life_attribute_pairs,
)

COVERS = (
    "data/",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def test_life_attribute_pairs() -> None:
    failures = check_life_attribute_pairs()
    assert not failures, _render_failures(failures)


def test_injury_soul_damage() -> None:
    failures = check_injury_soul_damage()
    assert not failures, _render_failures(failures)
