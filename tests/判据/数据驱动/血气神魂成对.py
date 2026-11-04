"""判据 数据驱动-011｜血气神魂成对

域：数据驱动
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：基础属性血气/神魂必须成对同值；发展效果允许单轴，双写必须同值。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：血气神魂成对规则被违反，但当前检查未报错。
"""
from tests.支持.审查.数据驱动 import check_life_attribute_pairs

COVERS = (
    "game/",
    "launch/",
    "message/",
    "data/",
    "系统架构.md",
    "微服务边界规范.md",
)
ALWAYS = False


def _render_failures(items):
    return [item.render() if hasattr(item, "render") else str(item) for item in items]


def test_life_attribute_pairs() -> None:
    failures = check_life_attribute_pairs()
    assert not failures, _render_failures(failures)
