"""判据 数据驱动-013｜价格权重覆盖

域：数据驱动
规则来源：系统架构.md、微服务边界规范.md、data 组件说明与判据口径
判什么：可交易实体必须有正数参考价；随机实体必须有正整数权重；成品价不得低于材料价。
不判什么：不判未列出的相邻规则、内容强度与文案风格。
覆盖：见 COVERS。
反例：价格权重覆盖规则被违反，但当前检查未报错。
"""
from tests.支持.审查.数据驱动 import check_economy_fields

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


def test_economy_fields() -> None:
    failures = check_economy_fields()
    assert not failures, _render_failures(failures)
